"""A wheel gesture shared by the native model list and the instance canvas."""
from math import ceil, floor
import time

from prism import controls as ui


class RowGlide:
    glide_job = glide_time = None
    glide_speed = glide_remainder = 0.

    def cancel_glide(self, event=None):
        if self.glide_job:
            self.after_cancel(self.glide_job)
            self.glide_job = None
        self.glide_speed = self.glide_remainder = 0.

    def wheel_rows(self, ticks, current, maximum, rows):
        """Keep precise deltas. Only the final position snaps to the row grid."""
        if not ticks or maximum <= 0:
            return "break"
        if not ui.MOTION or not self.winfo_ismapped():
            if self.glide_job or ticks*self.glide_remainder < 0:
                self.cancel_glide()
            total = self.glide_remainder + ticks
            steps = int(total)
            self.glide_remainder = total - steps
            if steps:
                self.show_rows(max(0, min(round(current)+steps, maximum)))
            return "break"

        # Reversing discards the unfinished part of the old gesture. Repeated
        # events change the target of the same timer, even on precision wheels.
        continuing = self.glide_job and ticks*self.glide_speed > 0
        ahead = self.glide_target if continuing else current
        target = max(0., min(ahead + ticks*rows, maximum))
        if target == current:
            self.cancel_glide()
            return "break"
        self.glide_target = target
        if not continuing:
            self.glide_last = time.perf_counter()
        self.glide_time = self.glide_last
        self.glide_speed = (target-current)/.235
        self.glide_origin = current
        if not continuing:
            lead = min(.16, abs(ticks)*.16, abs(target-current))
            self.glide_origin += lead if ticks > 0 else -lead
            self.show_rows(self.glide_origin)
        if not self.glide_job:
            self.glide_job = self.after(12, self.glide_frame)
        return "break"

    def glide_frame(self):
        self.glide_job = None
        self.glide_last = time.perf_counter()
        progress = min(1., (self.glide_last-self.glide_time)/.235) if ui.MOTION else 1.
        # Blend fine wheel deltas into the nearest detent during the slow
        # part of the coast so that no half-visible item stays at either end.
        target = self.glide_target
        end = floor(target+.5) if self.glide_speed > 0 else ceil(target-.5)
        snap = max(0., (progress-.4)/.6)
        position = target + (self.glide_origin-target)*(1-progress)**3
        position += (end-target)*snap*snap*(3-2*snap)
        self.show_rows(position)
        if progress < 1:
            self.glide_job = self.after(12, self.glide_frame)
        else:
            self.glide_speed = 0.
