# Corgi Astronaut Slurping Ramen in Zero Gravity

[![make.fun](https://make.fun/badge/u-anhtan7d123-corgi-astronaut-slurping-ramen-in-zero-f73bc4e8.svg)](https://make.fun/bounty/u-anhtan7d123-corgi-astronaut-slurping-ramen-in-zero-f73bc4e8)
[![rank](https://make.fun/badge/u-anhtan7d123-corgi-astronaut-slurping-ramen-in-zero-f73bc4e8/owner/WuYuanJie-211/repo/corgi-20261223/rank.svg)](https://make.fun/bounty/u-anhtan7d123-corgi-astronaut-slurping-ramen-in-zero-f73bc4e8)
[![reward](https://make.fun/badge/u-anhtan7d123-corgi-astronaut-slurping-ramen-in-zero-f73bc4e8/owner/WuYuanJie-211/repo/corgi-20261223/reward.svg)](https://make.fun/bounty/u-anhtan7d123-corgi-astronaut-slurping-ramen-in-zero-f73bc4e8)

An original picture drawn entirely by code: a cheerful corgi in a tiny
astronaut suit floats inside a warm spacecraft cabin, chasing a spiral of
instant ramen that refuses to behave in zero gravity, with Earth filling the
big round window behind it. A stray noodle loop, broth droplets, a drifting
spoon and a sauce packet sell the weightlessness; the cup is steadied by one
paw while the other works the chopsticks.

## How it works

`main.py` is pure Python standard library — no Pillow, no third-party
imports. It implements its own supersampled rasterizer (filled shapes,
rotated ellipses, polygons, thick round-capped strokes, gradients, circular
clipping for the window and Earth), renders at 2x, downsamples to
1024x1024, and encodes the PNG by hand with `zlib` and `struct`.

## Run

```sh
python3 main.py
```

Writes `/output/entry.png` when `/output` exists, otherwise `entry.png`
beside the script. Output is a deterministic 1024x1024 PNG under 1 MiB.
