"""PostgreSQL storage adapter for an isolated synthetic database only."""
from pathlib import Path
import os
import psycopg
from lane import Lane
from independent_state import State

class Pg:
    def __init__(self,dsn): self.conn=psycopg.connect(dsn,autocommit=True)
    def execute(self,statement,params=None):
        # All SQL strings are static templates in the application; inputs are bound values.
        if statement=='BEGIN IMMEDIATE':
            self.conn.execute('BEGIN');return self.conn.execute('SELECT pg_advisory_xact_lock(56598813)')
        return self.conn.execute(statement.replace('?', '%s'),() if params is None else params)
    def executescript(self,script):
        with self.conn.transaction():
            for statement in script.split(';'):
                if statement.strip():self.conn.execute(statement)
    def commit(self):self.conn.execute('COMMIT')
    def rollback(self):self.conn.execute('ROLLBACK')
    def close(self):self.conn.close()
    def __enter__(self):self.execute('BEGIN IMMEDIATE');return self
    def __exit__(self,*err):
        if err[0]:self.rollback()
        else:self.commit()

SCHEMA='''
CREATE TABLE IF NOT EXISTS commands(k TEXT PRIMARY KEY, source TEXT UNIQUE, binding TEXT, public TEXT, phase TEXT, tries INT default 0, reason TEXT, intent TEXT);
CREATE TABLE IF NOT EXISTS audit(k TEXT, phase TEXT, stamp TIMESTAMPTZ DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE IF NOT EXISTS lane(id TEXT PRIMARY KEY, admission TEXT UNIQUE, capability TEXT, version INT, public TEXT, consent TEXT, approved TEXT, received BIGINT);
CREATE TABLE IF NOT EXISTS lane_events(seq BIGSERIAL PRIMARY KEY,id TEXT, version INT, event TEXT, actor TEXT, stamp TIMESTAMPTZ DEFAULT CURRENT_TIMESTAMP);
'''
class PgState(State):
    # The first hosted rehearsal must run exactly one instance. The file lock
    # serializes external publication operations in that instance only.
    def __init__(self,db):self.db=db; self.filename=Path('/tmp/mahalla-synthetic-worker')

class PgLane(Lane):
    def __init__(self,dsn,reviewer):
        db=Pg(dsn)
        # Refuse an untagged database. Provision/init, if authorized, is separate and must be a blank synthetic DB.
        row=db.execute('SELECT current_database()').fetchone()
        if row != ('mahalla_synthetic_only',):raise RuntimeError('isolated DB name did not match')
        self.state=PgState(db);self.db=db;self.reviewer=reviewer
        self.db.executescript(SCHEMA)
    def event(self,key,v,action,actor=None):
        self.db.execute('INSERT INTO lane_events(id,version,event,actor) VALUES(?,?,?,?)',(key,v,action,actor))
