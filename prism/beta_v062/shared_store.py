"""Versioned shared-data repository. No network operation on a cache hit."""
from __future__ import annotations
import sqlite3, hashlib, gzip, json, fcntl, os
from pathlib import Path
from datetime import datetime
from dataclasses import dataclass
from typing import Callable

def sha(b:bytes)->str:return hashlib.sha256(b).hexdigest()
def time(s:str)->datetime:
    d=datetime.fromisoformat(s.replace("Z","+00:00"))
    if d.tzinfo is None: raise ValueError("timestamp must include timezone")
    return d

@dataclass(frozen=True)
class Record:
    key:str
    revision:str
    digest:str
    source:str
    observed_at:str
    data_as_of:str
    payload:bytes

class SharedStore:
    def __init__(self,root):
        self.root=Path(root).resolve()
        self.root.mkdir(parents=True,exist_ok=True)
        self.locks=self.root/'locks';self.locks.mkdir(exist_ok=True)
        self.db=self.root/'shared.sqlite3'
        with self._connect() as c:
            c.executescript("""
            CREATE TABLE IF NOT EXISTS objects(sha TEXT PRIMARY KEY, bytes_gzip BLOB NOT NULL,size INT NOT NULL);
            CREATE TABLE IF NOT EXISTS versions(
              key TEXT NOT NULL, revision TEXT NOT NULL,sha TEXT NOT NULL REFERENCES objects(sha),
              source TEXT NOT NULL, observed_at TEXT NOT NULL,data_as_of TEXT NOT NULL,
              PRIMARY KEY(key,revision));
            """)
    def _connect(self):
        c=sqlite3.connect(self.db,timeout=30)
        c.execute('PRAGMA foreign_keys=ON')
        return c
    def get(self,key,revision):
        with self._connect() as c:
            row=c.execute('SELECT v.sha,v.source,v.observed_at,v.data_as_of,o.bytes_gzip,o.size FROM versions v JOIN objects o ON v.sha=o.sha WHERE v.key=? AND v.revision=?',(key,revision)).fetchone()
        if row is None:return None
        digest,source,at,valid,compressed,size=row
        b=gzip.decompress(compressed)
        if len(b)!=size or sha(b)!=digest:raise ValueError('shared data checksum mismatch')
        return Record(key,revision,digest,source,at,valid,b)
    def put(self,key,revision,b,*,source,observed_at,data_as_of,validator=None):
        if not all(isinstance(x,str) and x for x in (key,revision,source)):raise ValueError('nonempty key/revision/source required')
        if time(data_as_of)>time(observed_at):raise ValueError('future data')
        if not isinstance(b,bytes) or not b:raise ValueError('empty payload')
        if validator:validator(b)
        h=sha(b)
        with self._connect() as c:
            c.execute('BEGIN IMMEDIATE')
            prior=c.execute('SELECT sha,source,observed_at,data_as_of FROM versions WHERE key=? AND revision=?',(key,revision)).fetchone()
            if prior and prior!=(h,source,observed_at,data_as_of):raise ValueError('immutable revision conflict: create a new revision')
            c.execute('INSERT OR IGNORE INTO objects VALUES(?,?,?)',(h,gzip.compress(b,mtime=0),len(b)))
            c.execute('INSERT OR IGNORE INTO versions VALUES(?,?,?,?,?,?)',(key,revision,h,source,observed_at,data_as_of))
        return self.get(key,revision)
    def get_or_collect(self,key,revision,collector:Callable[[],tuple[bytes,dict]],validator=None):
        # Only the central collector has a callback; specialists use get(), never this method.
        # Across processes using the same filesystem, one fetch for a given key/revision.
        lock=self.locks/(sha(json.dumps([key,revision]).encode())+'.lock')
        with lock.open('a') as f:
            fcntl.flock(f,fcntl.LOCK_EX)
            old=self.get(key,revision)
            if old is not None:
                if validator:validator(old.payload)
                return old,'CACHE_HIT'
            b,meta=collector()
            return self.put(key,revision,b,validator=validator,**meta),'COLLECTED'
    def stats(self):
        with self._connect() as c:
            return dict(versions=c.execute('SELECT count(*) FROM versions').fetchone()[0],objects=c.execute('SELECT count(*) FROM objects').fetchone()[0],raw_bytes=c.execute('SELECT coalesce(sum(size),0) FROM objects').fetchone()[0],compressed_bytes=c.execute('SELECT coalesce(sum(length(bytes_gzip)),0) FROM objects').fetchone()[0])
