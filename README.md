# CARLA on ARM

Run [CARLA](https://carla.org) 0.9.15 on ARM Linux (aarch64), tested on an NVIDIA GB10.

![All twelve CARLA towns, rendered on a GB10](docs/towns.jpg)

- **Server:** the official x86-64 server runs through [box64](https://github.com/ptitSeb/box64). The CPU code is translated; rendering uses the native ARM NVIDIA Vulkan driver.
- **Client:** the Python API is built from source for aarch64, so models and client code run natively.

## Install

You need an NVIDIA driver with Vulkan, conda, git, cmake, ninja and gcc. CARLA takes about 28 GB of disk with the additional maps.

```bash
./setup_server.sh --maps          # builds box64, downloads CARLA; leave out --maps for the basic towns only

conda env create -n carla-arm -f environment.yml
conda activate carla-arm
./build_client.sh                 # builds the carla wheel, about 3 minutes on a GB10
uv pip install ~/carla-arm/client/dist/carla-0.9.15-*.whl
```

If you already have CARLA 0.9.15, copy it to `~/carla-arm/carla_0.9.15` or set `CARLA_ROOT`.

## Use

```bash
./run_server.sh                                      # headless, port 2000, Epic quality
./run_server.sh -carla-rpc-port=2100
./stop_server.sh                                     # stops your servers
```

Client code is the usual CARLA API:

```python
import carla

client = carla.Client("127.0.0.1", 2000)
client.set_timeout(300)
world = client.load_world("Town12")
```

## x86 memory ordering

Unreal passes work between threads through a lock-free queue that is only correct with x86 memory ordering. ARM reorders memory accesses more freely, and box64 does not correct for that by default. The queue then loses its head, and the server crashes with a segmentation fault now and then. This happened when loading Town13 (`FLockFreePointerFIFOBase::Pop`).

`run_server.sh` therefore sets `BOX64_DYNAREC_STRONGMEM=1`. `tests/queue_test.c` is a small copy of that queue that shows the difference:

| Where the same x86 program ran | Result |
|---|---|
| x86 CPU | Passes, 39 million items |
| GB10, box64 default (level 0) | Fails within 0.02 s, 3 of 3 runs |
| GB10, levels 1, 2, 3 and 4 | Passes, 3 of 3 runs at each level, about 10 million items each |

In CARLA, one of 11 Town13 loads crashed before this change and none of 24 did after it. A 15-minute run with 60 cars and three 800x600 cameras also finished (10,252 ticks).

Level 1 makes a tick 15 to 35% slower. On CPUs older than ARMv8.4, box64 has to use a weaker method at level 1, so set `BOX64_DYNAREC_STRONGMEM=4` there.

## Crash fixes, for x86 too

Four crashes in the official CARLA 0.9.15 server come from Unreal's or CARLA's own code, not from ARM. `patch_server.py` fixes them by changing about 200 bytes of the server program. `setup_server.sh` applies it. On an x86 machine, run it yourself:

```bash
python patch_server.py /path/to/CARLA_0.9.15              # keeps the original as a backup
python patch_server.py /path/to/CARLA_0.9.15 --restore    # puts it back
```

| Crash | Cause | Fix |
|---|---|---|
| Now and then while loading a map (`FStagingManager::AcquireBuffer`, `FVulkanAllocation::BindImage`) | Threads read the list of GPU memory blocks without a lock while other threads grow and move it | Reserve the list's memory once, and use one lock for all writers |
| After about 50 map changes, in different places | A GPU allocation stores its block number in 13 bits, so 8192 at most, and the numbers of freed buffer blocks are never reused | Reuse them |
| `-quality-level=Low` and then `load_world` (`FVulkanVertexInputStateInfo::Generate`) | CARLA sets `r.EarlyZPass` again during the map change, which rebuilds the render state of a half-loaded map | Skip that setting |
| A camera without a `hero` car on Town11, 12 or 13 | CARLA puts sensors on unloaded map tiles to sleep, then uses their emptied data stream | Keep the stream valid |

The script accepts only the official 0.9.15 Linux server and checks every byte it replaces. The comments in it explain each change.

`tests/map_changes.py` changes maps with 25 cars and random cameras. x86 is a server with two RTX 4090 cards.

| Test | Original | Patched |
|---|---|---|
| Map changes, x86 | Crashed after 56 | 90, no crash |
| Map changes at Low quality, x86 | Crashed at the first | 64, 64 and 66, no crash |
| Map changes, GB10 | Crashed at the memory list within 12 minutes | 153 and 150, no crash |
| Cameras without a hero car, x86 | Crashed (Town12) | Town11, 12 and 13, no crash |
| Cameras without a hero car, GB10 | Crashed (Town12) | Town12 and 13, no crash |
| Highest block number used after 27 map changes, x86 | 4,876 of 8,192 | 2,664, and the same after 90 |

## Long runs

`supervise.py` restarts a job that crashed or got stuck. It watches the job's output and the simulator's frame number, and kills the job and every server it started before trying again. It works on x86 too.

```bash
python supervise.py --log eval.log --port 2000 --stall 300 -- python my_resumable_job.py
```

## Bench2Drive

`setup_server.sh` makes `CarlaUE4.sh` start the server through box64, so [Bench2Drive](https://github.com/Thinklab-SJTU/Bench2Drive) needs no changes. `bench2drive.sh` runs its evaluator under the watchdog:

```bash
OUT=~/b2d_test ROUTES=24781,24841 ./bench2drive.sh                  # two routes with the rule-based NPC agent
OUT=~/b2d_mine AGENT=my_agent.py AGENT_CONFIG=my.json ./bench2drive.sh    # all 220 routes with your agent
```

We ran 24 of its 220 routes on a GB10, two in each of the 12 towns it uses, with the rule-based NPC agent and the crash fixes. All 24 ran to a result in one go, without a server crash or restart. The agent completed 9 and failed 15, by getting blocked (8), reaching Bench2Drive's time limit (6) or leaving the route (1). Driving took 34 minutes.

## Results on GB10

Epic quality, synchronous mode at 20 simulated ticks per second.

| Test | Time per tick |
|---|---|
| One car with RGB, depth and segmentation cameras at 800x600 plus a 32-channel lidar (Town10HD) | 47 ms |
| 30 autopilot cars, no sensors (Town10HD) | 19 ms |
| One car with one 800x600 camera, 12 towns | 10 to 48 ms |

![RGB, depth, segmentation and lidar at two moments](docs/sensors.jpg)

### Match with x86

`check.py` drives one car with the same fixed controls on both machines (Town10HD, about 52 m). CARLA does not repeat exactly even on one machine, so the last two rows are the yardstick.

| Compared | Largest position gap | RGB at the start | Segmentation at the start |
|---|---|---|---|
| ARM and x86, three x86 runs | 0.48 to 1.05 m | 30 to 35 dB PSNR | 99% of pixels agree |
| ARM and ARM | 0.57 m | 31 dB | 99% |
| x86 and x86 | 1.27 m | 30 dB | 99% |

ARM and x86 differ no more than two runs on the same machine. x86 is an i7-11700K with an RTX 3070.

```bash
python check.py record --out arm.npz        # on each machine, with its server running
python check.py compare x86.npz arm.npz
```

## Files

| File | What it does |
|---|---|
| `setup_server.sh` | Builds box64, downloads CARLA and applies the crash fixes |
| `run_server.sh`, `stop_server.sh` | Start and stop the server |
| `patch_server.py` | Fixes four crashes in the CARLA server, on ARM and x86 |
| `build_client.sh`, `patches/` | Build the Python client with GCC |
| `supervise.py` | Restarts a CARLA job that crashes or gets stuck |
| `bench2drive.sh` | Runs Bench2Drive's evaluator under the watchdog |
| `tests/queue_test.c` | Shows why box64 must emulate x86 memory ordering |
| `tests/map_changes.py` | Changes maps under load until the server dies or the time is up |
| `check.py` | Drives, records sensors and compares two machines |
| `soak.py` | Long run with traffic, pedestrians and cameras |
