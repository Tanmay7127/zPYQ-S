"""Thread-independent progress accounting for the desktop status panel."""
from dataclasses import dataclass
from time import monotonic


def duration(seconds):
    seconds=max(0,int(seconds))
    minutes,seconds=divmod(seconds,60)
    hours,minutes=divmod(minutes,60)
    if hours:
        return f"{hours}h {minutes:02d}m"
    if minutes:
        return f"{minutes}m {seconds:02d}s"
    return f"{seconds}s"


@dataclass
class TaskProgress:
    title: str
    scan: bool = False
    started: float = 0
    completed: int = 0
    total: int | None = None
    count_started: float | None = None
    last_completion: float | None = None
    detail: str = ""
    active: bool = True
    indeterminate: bool = True
    cancelling: bool = False
    ended: float | None = None
    outcome: str = ""

    def __post_init__(self):
        self.detail=self.title

    @classmethod
    def begin(cls,title,scan=False,now=None):
        return cls(title,scan,monotonic() if now is None else now)

    def update(self,i,n,detail,now=None):
        now=monotonic() if now is None else now
        self.detail=str(detail)
        if n>0:
            if self.total!=n or self.count_started is None:
                self.count_started=now
                self.last_completion=None
            previous=self.completed
            self.total=n
            self.completed=min(n,max(0,i))
            if self.completed>previous:
                self.last_completion=now
            self.indeterminate=False
        else:
            # Discovery and finalizing phases have no measurable total.
            # Keep the last known PDF count instead of falsely resetting it.
            self.indeterminate=True

    def cancel(self):
        self.cancelling=True

    def finish(self,payload=None,error=False,now=None):
        self.active=False
        self.indeterminate=False
        self.ended=monotonic() if now is None else now
        if error:
            self.outcome="Failed"
            self.detail=f"Operation failed: {payload}"
            return
        if self.scan and isinstance(payload,dict):
            self.total=payload["found"]
            self.completed=payload["scanned"]
            self.outcome="Cancelled" if payload.get("cancelled") else "Complete"
            self.detail=f'Scan {self.outcome.lower()} · {payload["errors"]} read errors'
            if self.total==0 and self.outcome=="Complete":
                self.detail="Scan complete · No PDFs found"
        else:
            self.outcome="Complete"
            self.detail="Operation complete"
            if self.total is not None: self.completed=self.total

    @property
    def status(self):
        if self.cancelling and self.active:
            return "Cancelling… waiting for the current operation to stop"
        return self.detail

    @property
    def percent(self):
        if self.total:
            return min(100,100*self.completed//self.total)
        return 0

    @property
    def counts(self):
        if self.total is None:
            return "Finding files…" if self.scan and self.active else ""
        if self.total==0:
            return "0 files found"
        noun="PDFs" if self.scan else "items"
        return f"{self.completed:,}/{self.total:,} {noun} processed  ·  {self.total-self.completed:,} remaining  ·  {self.percent}%"

    def timing(self,now=None):
        now=monotonic() if now is None else now
        elapsed=(self.ended if self.ended is not None else now)-self.started
        label=f"Elapsed {duration(elapsed)}"
        if not self.active or not self.scan or self.cancelling:
            return label
        if self.indeterminate:
            return label + ("  ·  Finalizing catalog…" if self.total is not None else "")
        if self.completed and self.total and self.completed<self.total and self.count_started is not None:
            # Estimate only the remaining PDF-processing time. OCR pages vary in duration.
            # Use completed-file timing, not time spent waiting on a still-running page.
            seconds=max(0,(self.last_completion or now)-self.count_started)
            remaining=seconds/self.completed*(self.total-self.completed)
            return label+f"  ·  Est. remaining {duration(remaining)}"
        if self.total and self.completed<self.total:
            return label+"  ·  Estimating remaining time…"
        return label
