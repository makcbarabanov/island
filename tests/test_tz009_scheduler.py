"""Timing checks of the existing cron entry without sleeping or connecting."""
import importlib.util
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo


def load_job():
    path=Path(__file__).resolve().parents[1]/'scripts/publish_feed_day.py'
    spec=importlib.util.spec_from_file_location('tz009_publish_job',path)
    module=importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_waits_for_235959_before_opening_transaction(monkeypatch):
    import psycopg2
    import feed_core
    job=load_job();events=[]
    now=datetime(2026,12,10,23,59,1,500000,ZoneInfo('Europe/Moscow'))
    class Clock:
        @staticmethod
        def now(tz):return now
    class Cursor:
        def __enter__(self):events.append('cursor');return self
        def __exit__(self,*args):pass
    class Connection:
        def cursor(self,**kw):return Cursor()
        def commit(self):events.append('commit')
        def close(self):events.append('close')
    def connect(**kw):events.append('connect');return Connection()
    def sleep(seconds):events.append(('sleep',seconds))
    def publish(cur,day):events.append(('publish',day));return {'personal':0,'collective':'created'}
    monkeypatch.setattr(job,'datetime',Clock)
    monkeypatch.setattr(job.time,'sleep',sleep)
    monkeypatch.setattr(psycopg2,'connect',connect)
    monkeypatch.setattr(feed_core,'ensure_feed_posts',lambda cur:events.append('ensure'))
    monkeypatch.setattr(feed_core,'prepare_real_feed',lambda cur:events.append('prepare'))
    monkeypatch.setattr(feed_core,'publish_due_day_posts',publish)
    assert job.main()==0
    assert events[:3]==['connect',('sleep',57.5),'cursor']
    assert ('publish',now.date()) in events
    assert events[-2:]==['commit','close']


def test_does_not_publish_before_scheduled_minute(monkeypatch):
    job=load_job()
    class Clock:
        @staticmethod
        def now(tz):return datetime(2026,12,10,23,58,59,tzinfo=ZoneInfo('Europe/Moscow'))
    monkeypatch.setattr(job,'datetime',Clock)
    assert job.main()==0
