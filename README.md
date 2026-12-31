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
./run_server.sh -carla-rpc-port=2100 -quality-level=Low
./stop_server.sh                                     # stops your servers
```

Client code is the usual CARLA API:

```python
import carla

client = carla.Client("127.0.0.1", 2000)
client.set_timeout(120)
world = client.load_world("Town12")
```

Things to know:

- **Large maps (Town11, 12, 13)** load only the area around a car with `role_name` set to `hero`. A camera spawned without one crashes the server. Native x86 crashed in the same test.
- **Use `stop_server.sh`.** A server in synchronous mode whose client has gone ignores a normal stop signal and keeps its port.
- **Give `load_world` time:** Town12 took 21 s and Town13 47 s.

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
| `check.py` | Drives, records sensors and compares two machines |
