"""Exercise a CARLA 0.9.15 server and compare two machines.

    python check.py record --out arm.npz [--town Town10HD_Opt] [--port 2000]     # on each machine, with its own server
    python check.py compare x86.npz arm.npz

`record` runs in synchronous mode: first one car with fixed controls and no traffic, recorded by four sensors, then a car on
autopilot among other traffic. It needs numpy and the carla module.
"""

from __future__ import annotations

import argparse
import platform
import queue
import time
from typing import Any

import numpy as np

DT = 0.05
WIDTH, HEIGHT = 800, 600
SENSORS = {
    "rgb": ("sensor.camera.rgb", {"image_size_x": WIDTH, "image_size_y": HEIGHT, "fov": 90}),
    "depth": ("sensor.camera.depth", {"image_size_x": WIDTH, "image_size_y": HEIGHT, "fov": 90}),
    "semantic": ("sensor.camera.semantic_segmentation", {"image_size_x": WIDTH, "image_size_y": HEIGHT, "fov": 90}),
    "lidar": (
        "sensor.lidar.ray_cast",
        {
            "channels": 32,
            "range": 50,
            "points_per_second": 320000,
            "rotation_frequency": 20,
            "dropoff_general_rate": 0,
            "noise_stddev": 0,
        },
    ),
}


def pose(actor: Any) -> list[float]:
    t, v = actor.get_transform(), actor.get_velocity()
    loc, rot = t.location, t.rotation
    return [loc.x, loc.y, loc.z, rot.pitch, rot.yaw, rot.roll, v.x, v.y, v.z]


def decode(kind: str, data: Any) -> np.ndarray:
    if kind == "lidar":
        return np.frombuffer(data.raw_data, np.float32).reshape(-1, 4).copy()
    bgra = np.frombuffer(data.raw_data, np.uint8).reshape(data.height, data.width, 4)
    if kind == "rgb":
        return bgra[:, :, 2::-1].copy()
    if kind == "semantic":
        return bgra[:, :, 2].copy()
    b, g, r = (bgra[:, :, i].astype(np.float32) for i in range(3))
    return (r + g * 256 + b * 65536) / (256**3 - 1) * 1000  # metres


def fixed_control(carla: Any, tick: int) -> Any:
    """Accelerate, steer left and right, then brake."""
    steer = 0.0 if tick < 60 else 0.15 * np.sin((tick - 60) / 12)
    return carla.VehicleControl(throttle=0.5 if tick < 140 else 0.0, steer=float(steer), brake=0.0 if tick < 140 else 0.6)


def next_frame(q: queue.Queue[Any], frame: int) -> Any:
    while True:
        data = q.get(timeout=20)
        if data.frame >= frame:
            return data


def fixed_drive(carla: Any, world: Any, ticks: int, keep: list[int]) -> dict[str, Any]:
    lib = world.get_blueprint_library()
    model = lib.find("vehicle.tesla.model3")
    model.set_attribute("role_name", "hero")  # large maps load only the area around the hero
    car = world.spawn_actor(model, world.get_map().get_spawn_points()[0])
    sensors, queues = [], {}
    try:
        for name, (kind, attrs) in SENSORS.items():
            bp = lib.find(kind)
            for k, v in attrs.items():
                bp.set_attribute(k, str(v))
            z = 2.4 if name == "lidar" else 1.6
            sensor = world.spawn_actor(bp, carla.Transform(carla.Location(x=0.0 if name == "lidar" else 1.4, z=z)), attach_to=car)
            queues[name] = queue.Queue()
            sensor.listen(queues[name].put)
            sensors.append(sensor)
        for _ in range(20):  # let the car settle and the textures load
            frame = world.tick()
            for q in queues.values():
                next_frame(q, frame)
        path, seconds, out = [pose(car)], [], {}
        for tick in range(ticks):
            car.apply_control(fixed_control(carla, tick))
            start = time.perf_counter()
            frame = world.tick()
            data = {name: next_frame(q, frame) for name, q in queues.items()}
            seconds.append(time.perf_counter() - start)
            path.append(pose(car))
            if tick in keep:
                out |= {f"{name}/{tick:03d}": decode(name, d) for name, d in data.items()}
        return out | {"fixed_path": np.array(path), "fixed_seconds": np.array(seconds)}
    finally:
        for actor in [*sensors, car]:
            actor.destroy()


def traffic_drive(carla: Any, client: Any, world: Any, ticks: int, cars: int, tm_port: int) -> dict[str, Any]:
    tm = client.get_trafficmanager(tm_port)
    tm.set_synchronous_mode(True)
    tm.set_random_device_seed(0)
    lib = world.get_blueprint_library()
    models = [b for b in sorted(lib.filter("vehicle.*"), key=lambda b: b.id) if int(b.get_attribute("number_of_wheels")) == 4]
    points = world.get_map().get_spawn_points()
    actors, hits = [], []
    try:
        for i in range(min(cars, len(points))):
            actor = world.try_spawn_actor(models[i % len(models)], points[i])
            if actor is not None:
                actor.set_autopilot(True, tm_port)
                actors.append(actor)
        bump = world.spawn_actor(lib.find("sensor.other.collision"), carla.Transform(), attach_to=actors[0])
        bump.listen(lambda e: hits.append(e.frame))
        path, seconds = [], []
        for _ in range(ticks):
            start = time.perf_counter()
            world.tick()
            seconds.append(time.perf_counter() - start)
            path.append([pose(a) for a in actors])
        bump.destroy()
        return {"traffic_path": np.array(path), "traffic_seconds": np.array(seconds), "traffic_hits": np.array(hits)}
    finally:
        client.apply_batch([carla.command.DestroyActor(a) for a in actors])
        tm.set_synchronous_mode(False)


def record(args: argparse.Namespace) -> None:
    import carla

    client = carla.Client(args.host, args.port)
    client.set_timeout(120)
    start = time.perf_counter()
    world = client.load_world(args.town)
    print(f"loaded {args.town} in {time.perf_counter() - start:.1f} s", flush=True)
    world.set_weather(carla.WeatherParameters.ClearNoon)
    settings = world.get_settings()
    settings.synchronous_mode, settings.fixed_delta_seconds = True, DT
    world.apply_settings(settings)
    try:
        out = fixed_drive(carla, world, args.ticks, args.keep)
        print(f"fixed drive: {1000 * np.median(out['fixed_seconds']):.0f} ms per tick with {len(SENSORS)} sensors", flush=True)
        out |= traffic_drive(carla, client, world, args.ticks, args.cars, args.port + 6000)
        moved = np.linalg.norm(out["traffic_path"][-1, :, :2] - out["traffic_path"][0, :, :2], axis=1)
        print(
            f"traffic: {len(moved)} cars, {np.sum(moved > 5)} moved over 5 m, {1000 * np.median(out['traffic_seconds']):.0f} ms per tick"
        )
    finally:
        settings.synchronous_mode, settings.fixed_delta_seconds = False, None
        world.apply_settings(settings)
    np.savez_compressed(args.out, host=f"{platform.node()} {platform.machine()}", town=args.town, **out)


def compare(files: list[str]) -> None:
    a, b = (np.load(f) for f in files)
    print(f"A: {a['host']}   B: {b['host']}   town: {a['town']} / {b['town']}")
    x, y = a["fixed_path"], b["fixed_path"]
    gap = np.linalg.norm(x[:, :3] - y[:, :3], axis=1)
    yaw = np.abs((x[:, 4] - y[:, 4] + 180) % 360 - 180)
    length = np.linalg.norm(np.diff(x[:, :3], axis=0), axis=1).sum()
    print(
        f"fixed drive over {length:.1f} m: position gap at start {gap[0]:.4f} m, largest {gap.max():.4f} m, end {gap[-1]:.4f} m; largest yaw gap {yaw.max():.3f} deg"
    )
    for key in sorted(k for k in a.files if "/" in k and k in b.files):
        p, q = a[key], b[key]
        name = key.split("/")[0]
        if name == "rgb":
            diff = np.abs(p.astype(np.float64) - q)
            mse = np.mean(diff**2)
            text = f"mean difference {diff.mean():.2f} of 255, PSNR {10 * np.log10(255**2 / max(mse, 1e-9)):.1f} dB"
        elif name == "semantic":
            text = f"same class in {np.mean(p == q):.2%} of pixels"
        elif name == "depth":
            near = (p < 100) & (q < 100)
            text = f"median difference {np.median(np.abs(p - q)[near]):.4f} m, 99th percentile {np.percentile(np.abs(p - q)[near], 99):.3f} m"
        else:
            text = f"{len(p)} / {len(q)} points"
        print(f"{key:14s} {text}")
    for d in (a, b):
        moved = np.linalg.norm(d["traffic_path"][-1, :, :2] - d["traffic_path"][0, :, :2], axis=1)
        print(
            f"{str(d['host']):28s} fixed {1000 * np.median(d['fixed_seconds']):.0f} ms per tick, traffic {1000 * np.median(d['traffic_seconds']):.0f} ms per tick; {len(moved)} cars, mean distance {moved.mean():.1f} m, {len(d['traffic_hits'])} collision events for car 0"
        )


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="mode", required=True)
    q = sub.add_parser("record")
    q.add_argument("--host", default="127.0.0.1")
    q.add_argument("--port", type=int, default=2000)
    q.add_argument("--town", default="Town10HD_Opt")
    q.add_argument("--ticks", type=int, default=200)
    q.add_argument("--keep", type=int, nargs="+", default=[0, 60, 120, 180], help="ticks whose sensor data is saved")
    q.add_argument("--cars", type=int, default=30)
    q.add_argument("--out", required=True)
    q = sub.add_parser("compare")
    q.add_argument("files", nargs=2)
    args = p.parse_args()
    if args.mode == "record":
        record(args)
    else:
        compare(args.files)


if __name__ == "__main__":
    main()
