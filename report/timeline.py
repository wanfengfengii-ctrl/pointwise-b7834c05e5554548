from dataclasses import dataclass

from proof.releases import FixedRelease
from screen.receipts import DisplayReceipt


@dataclass(frozen=True)
class TimelineEntry:
    position: int
    left: int
    right: int
    total: int
    receipt: DisplayReceipt | None


def reconstruct_timeline(release: FixedRelease, receipts: tuple[DisplayReceipt, ...]):
    levels = {side: frame.level for side, frame in release.initial.items()}
    timeline = [TimelineEntry(0, levels['left'], levels['right'], sum(levels.values()), None)]
    for receipt in sorted(receipts, key=lambda item: item.position):
        levels[receipt.side] = receipt.level
        timeline.append(TimelineEntry(receipt.position, levels['left'], levels['right'],
                                      sum(levels.values()), receipt))
    return tuple(timeline)
