"""Shows how much of the national map each zoom takes, to decide what goes in the first download."""
import sys
from collections import Counter

import squares as sq

size, count = Counter(), Counter()
for (z, x, y), data in sq._tiles(sys.argv[1])[1]:
    size[z] += len(data); count[z] += 1
total = 0
for z in sorted(size):
    total += size[z]
    print(f"zoom {z}: {count[z]} tiles, {size[z] / 1e6:.1f} MB, {total / 1e6:.0f} MB so far")
