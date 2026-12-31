# CARLA on ARM

Run [CARLA](https://carla.org) 0.9.15 on ARM Linux (aarch64), tested on an NVIDIA GB10.

![All twelve CARLA towns, rendered on a GB10](docs/towns.jpg)

- **Server:** the official x86-64 server runs through [box64](https://github.com/ptitSeb/box64). The CPU code is translated; rendering uses the native ARM NVIDIA Vulkan driver.
- **Client:** the Python API is built from source for aarch64, so models and client code run natively.

It is not a native port of the server. That would need the Unreal Editor, which Epic does not provide for ARM Linux.

## Install

You need an NVIDIA driver with Vulkan, conda, git, cmake, ninja and gcc. CARLA takes about 28 GB of disk with the additional maps.

```bash
./setup_server.sh --maps          # builds box64, downloads CARLA; leave out --maps for the basic towns only

conda env create -n carla-arm -f environment.yml
conda activate carla-arm
./build_client.sh                 # builds the carla wheel, about 4 minutes on a GB10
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
client.set_timeout(120)
world = client.load_world("Town12")
```

## Avoid CARLA's own crashes and hangs

These problems are in CARLA 0.9.15 or its tools. The first three also happen on native x86.

| Problem | Cause | What to do |
|---|---|---|
| Segmentation fault after `load_world` | `-quality-level=Low` plus a map change. Unreal's Vulkan code gets an empty vertex layout (`FVulkanVertexInputStateInfo::Generate`) | Use the default Epic quality |
| Segmentation fault on Town11, 12 or 13 | A camera is far from any loaded part of the map. Large maps load only the area around a car with `role_name` set to `hero` | Spawn the hero car first and attach sensors to it |
| Server keeps its port and ignores a normal stop | Its client died in synchronous mode, so it waits for a tick that never comes | `./stop_server.sh`, which force-stops it |
| Parallel Bench2Drive runs die together | After one crash, the evaluator kills every CARLA server on that GPU | One evaluation per GPU |
| Bench2Drive sits still for 10 minutes | Its default timeout for a stuck server is 600 s | `supervise.py`, below |

`supervise.py` restarts a job that crashed or got stuck. It watches the job's output and the simulator's frame number, and kills the job and every server it started before trying again. It works on x86 too.

```bash
python supervise.py --log eval.log --port 2000 --stall 180 -- python my_resumable_job.py
```

## Bench2Drive

`setup_server.sh` makes `CarlaUE4.sh` start the server through box64, so [Bench2Drive](https://github.com/Thinklab-SJTU/Bench2Drive) needs no changes. `bench2drive.sh` runs its evaluator under the watchdog:

```bash
OUT=~/b2d_test ROUTES=24781,24841 ./bench2drive.sh                  # two routes with the rule-based NPC agent
OUT=~/b2d_mine AGENT=my_agent.py AGENT_CONFIG=my.json ./bench2drive.sh    # all 220 routes with your agent
```

## Results on GB10

Epic quality, synchronous mode at 20 simulated ticks per second.

| Test | Time per tick |
|---|---|
| One car with RGB, depth and segmentation cameras at 800x600 plus a 32-channel lidar (Town10HD) | 41 ms |
| 30 autopilot cars, no sensors (Town10HD) | 14 ms |
| One car with one 800x600 camera, 12 towns | 10 to 41 ms |

![RGB, depth, segmentation and lidar at two moments](docs/sensors.jpg)

### Match with x86

`check.py` drives one car with the same fixed controls on both machines (Town10HD, about 52 m). CARLA does not repeat exactly even on one machine, so the last two rows are the yardstick.

| Compared | Largest position gap | RGB at the start | Segmentation at the start |
|---|---|---|---|
| ARM and x86, two pairs | 0.27 m and 1.26 m | 30 dB PSNR | 99% of pixels agree |
| ARM and ARM | 0.57 m | 31 dB | 99% |
| x86 and x86 | 1.27 m | 30 dB | 99% |

ARM and x86 differ no more than two runs on the same machine. x86 is an i7-11700K with an RTX 3070. Its speed is not listed because it ran short of memory in this test.

```bash
python check.py record --out arm.npz        # on each machine, with its server running
python check.py compare x86.npz arm.npz
```

## Files

| File | What it does |
|---|---|
| `setup_server.sh` | Builds box64 and downloads CARLA |
| `run_server.sh`, `stop_server.sh` | Start and stop the server |
| `build_client.sh`, `patches/` | Build the Python client with GCC |
| `supervise.py` | Restarts a CARLA job that crashes or gets stuck |
| `bench2drive.sh` | Runs Bench2Drive's evaluator under the watchdog |
| `check.py` | Drives, records sensors and compares two machines |
| `soak.py` | Long run with traffic, pedestrians and cameras |
