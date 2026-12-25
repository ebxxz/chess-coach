"""Background analysis: one worker thread; the queue lives in the games table so it survives restarts."""
import logging
import threading
import time

log = logging.getLogger("coach.jobs")


class _Abort(Exception):
    """Raised from the progress callback to leave an analysis early."""


class Worker:
    def __init__(self, db, engine_factory, analyze):
        self.db = db
        self.engine_factory = engine_factory
        self.analyze = analyze
        self.engine = None
        self.current = None        # (game id, progress 0..1)
        self.cancelled = set()
        self.stopping = False
        self.wake = threading.Event()
        self.thread = threading.Thread(target=self._run, name="analysis", daemon=True)

    def start(self):
        with self.db.tx() as con:   # interrupted by a restart
            con.execute("UPDATE games SET status='queued' WHERE status='analyzing'")
        self.thread.start()

    def stop(self, timeout=10):
        self.stopping = True
        self.wake.set()
        if self.thread.is_alive():
            self.thread.join(timeout)
        self._drop_engine()

    def enqueue(self, ids=None):
        """ids: these games, also when already analysed. None: everything without a result."""
        now = time.time()
        with self.db.tx() as con:
            if ids is None:
                n = con.execute("UPDATE games SET status='queued', error=NULL, priority=0, queued_at=? "
                                "WHERE status IN ('new','error')", (now,)).rowcount
            else:
                n = 0
                for gid in dict.fromkeys(ids):
                    n += con.execute("UPDATE games SET status='queued', error=NULL, priority=1, queued_at=? "
                                     "WHERE id=? AND status!='analyzing'", (now, gid)).rowcount
        self.wake.set()
        return n

    def enqueue_new(self, ids):
        """Freshly imported games: behind the ones the user asked for."""
        now = time.time()
        with self.db.tx() as con:
            con.executemany("UPDATE games SET status='queued', queued_at=? WHERE id=? AND status='new'",
                            [(now, gid) for gid in ids])
        self.wake.set()

    def cancel(self, gid):
        current = self.current
        if current and current[0] == gid:
            self.cancelled.add(gid)

    def status(self):
        current = self.current
        queued = self.db.one("SELECT COUNT(*) n FROM games WHERE status='queued'")["n"]
        return {"running": current[0] if current else None, "progress": current[1] if current else 0.0,
                "queued": queued}

    def _take(self):
        with self.db.tx() as con:
            row = con.execute("SELECT id, pgn, user_color FROM games WHERE status='queued' ORDER BY priority DESC, "
                              "queued_at, played_at DESC, id DESC LIMIT 1").fetchone()
            if row:
                con.execute("UPDATE games SET status='analyzing' WHERE id=?", (row["id"],))
                self.current = (row["id"], 0.0)
            return row

    def _set_status(self, gid, status, error=None):
        with self.db.tx() as con:
            con.execute("UPDATE games SET status=?, error=? WHERE id=?", (status, error, gid))

    def _drop_engine(self):
        engine, self.engine = self.engine, None
        if engine is not None:
            try:
                engine.close()
            except Exception:
                log.exception("closing the engine failed")

    def _run(self):
        while not self.stopping:
            self.wake.clear()
            try:
                row = self._take()
                if row:
                    self._process(row["id"], row["pgn"], row["user_color"])
                    continue
            except Exception:
                log.exception("analysis worker")
                self.current = None
                self.wake.wait(2)
                continue
            if not self.stopping:
                self.wake.wait(30)

    def _process(self, gid, pgn, user_color):
        def progress(done, total):
            if self.stopping or gid in self.cancelled:
                raise _Abort
            self.current = (gid, min(1.0, done / total) if total else 0.0)

        try:
            if self.engine is None:
                self.engine = self.engine_factory()
            analysis = self.analyze(pgn, self.engine, depth=self.db.settings()["depth"], progress=progress,
                                    user_color=user_color)
            self.db.save_analysis(gid, analysis, user_color)
        except Exception as e:
            if self.stopping:
                self._set_status(gid, "queued")
            elif gid in self.cancelled:
                pass   # deleted
            else:
                log.warning("game %s could not be analysed", gid, exc_info=True)
                self._set_status(gid, "error", f"Analysis failed: {e or type(e).__name__}"[:300])
                self._drop_engine()   # it may be the engine that broke; start afresh for the next game
        finally:
            self.cancelled.discard(gid)
            self.current = None
