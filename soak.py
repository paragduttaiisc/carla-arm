"""Run traffic, pedestrians and cameras for a long time, to see whether a CARLA server stays responsive.

python soak.py --minutes 15 [--port 2000]
"""

from __future__ import annotations

import argparse
import faulthandler
import random
import time

import carla
import numpy as np


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--host", default="127.0.0.1")
    p.add_argument("--port", type=int, default=2000)
    p.add_argument("--town", default="Town03")
    p.add_argument("--minutes", type=float, default=15)
    p.add_argument("--cars", type=int, default=60)
    p.add_argument("--walkers", type=int, default=60)
    p.add_argument("--size", type=int, nargs=2, default=[320, 240], help="camera width and height")
    p.add_argument("--seed", type=int, default=0)
    args = p.parse_args()

    faulthandler.dump_traceback_later(args.minutes * 60 + 300, exit=True)
    random.seed(args.seed)
    client = carla.Client(args.host, args.port)
    client.set_timeout(60)
    world = client.load_world(args.town)
    settings = world.get_settings()
    settings.synchronous_mode, settings.fixed_delta_seconds = True, 0.05
    world.apply_settings(settings)
    tm = client.get_trafficmanager(args.port + 6000)
    tm.set_synchronous_mode(True)
    tm.set_random_device_seed(args.seed)

    lib = world.get_blueprint_library()
    models = sorted(lib.filter("vehicle.*"), key=lambda b: b.id)
    cars = [
        world.try_spawn_actor(models[i % len(models)], t) for i, t in enumerate(world.get_map().get_spawn_points()[: args.cars])
    ]
    cars = [c for c in cars if c is not None]
    for car in cars:
        car.set_autopilot(True, args.port + 6000)
    walkers = []
    for _ in range(args.walkers):
        spot = world.get_random_location_from_navigation()
        walker = world.try_spawn_actor(random.choice(lib.filter("walker.pedestrian.*")), carla.Transform(spot)) if spot else None
        if walker is not None:
            walkers.append((walker, world.spawn_actor(lib.find("controller.ai.walker"), carla.Transform(), attach_to=walker)))
    world.tick()
    for _, controller in walkers:
        controller.start()
        controller.go_to_location(world.get_random_location_from_navigation())
    images, cameras = [0], []
    for kind in ("rgb", "depth", "semantic_segmentation"):
        bp = lib.find("sensor.camera." + kind)
        bp.set_attribute("image_size_x", str(args.size[0]))
        bp.set_attribute("image_size_y", str(args.size[1]))
        camera = world.spawn_actor(bp, carla.Transform(carla.Location(x=1.5, z=2)), attach_to=cars[0])
        camera.listen(lambda _: images.__setitem__(0, images[0] + 1))
        cameras.append(camera)

    print(f"{len(cars)} cars, {len(walkers)} walkers", flush=True)
    start, seconds = time.time(), []
    while time.time() - start < args.minutes * 60:
        t = time.time()
        world.tick()
        seconds.append(time.time() - t)
        if len(seconds) % 2000 == 0:
            print(
                f"{time.time() - start:5.0f} s: {len(seconds)} ticks, {images[0]} images, slowest {max(seconds):.2f} s",
                flush=True,
            )
    ms = 1000 * np.array(seconds)
    print(
        f"DONE {len(ms)} ticks, {images[0]} images, median {np.median(ms):.0f} ms, p99 {np.percentile(ms, 99):.0f} ms, slowest {ms.max():.0f} ms",
        flush=True,
    )
    for camera in cameras:
        camera.stop()
        camera.destroy()
    for walker, controller in walkers:
        controller.stop()
        controller.destroy()
        walker.destroy()
    client.apply_batch([carla.command.DestroyActor(c) for c in cars])
    tm.set_synchronous_mode(False)
    settings.synchronous_mode, settings.fixed_delta_seconds = False, None
    world.apply_settings(settings)


if __name__ == "__main__":
    main()
