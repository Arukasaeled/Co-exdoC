"""One queue slot per profile and key, with a frozen revision and interruptible spacing."""
from dataclasses import dataclass, field


@dataclass
class LaunchPlan:
    waiting: dict = field(default_factory=dict)
    results: dict = field(default_factory=dict)
    failed: dict = field(default_factory=dict)
    paused: bool = False
    due: float = 0
    remaining: float = 0
    in_flight: str = ""

    def start(self,cards):
        if self.waiting or self.in_flight:
            raise ValueError("已有启动队列")
        self.results.clear()
        self.failed.clear()
        self.waiting.update((c.run_id,c) for c in cards)
        self.paused=False
        self.due=self.remaining=0

    def pause(self,now):
        if not self.paused:
            self.remaining=max(0,self.due-now)
            self.paused=True

    def resume(self,now):
        self.due=now+self.remaining
        self.paused=False

    def record(self,card,outcome,error=False):
        self.results[card.run_id]=(card.display_name,outcome)
        if error:
            self.failed[card.run_id]=card

    def cancel(self):
        for card in self.waiting.values():
            self.record(card,"已取消，未启动")
        self.waiting.clear()
        self.paused=False


def enabled(card, pid, pending, closing, queued, counting, stale):
    if counting or stale:
        return False,False
    free=card.run_id not in pending and card.run_id not in closing and card.run_id not in queued
    return free and not card.error and (not closing or bool(pid)), free and bool(pid) and not closing
