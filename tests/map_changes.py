"""Change maps under load until the server dies or the time is up. The unpatched CARLA 0.9.15 server dies after about 50.

python tests/map_changes.py --port 2000 --minutes 15
"""

import argparse
import random
import time

import carla

MAPS = ["Town03", "Town05", "Town10HD", "Town04", "Town02", "Town01"]
SENSORS = ["rgb", "depth", "semantic_segmentation", "instance_segmentation"]


def one_map(client: carla.Client, town: str, rng: random.Random) -> None:
    world = client.load_world(town)
    settings = world.get_settings()
    settings.synchronous_mode, settings.fixed_delta_seconds = True, 0.05
    world.apply_settings(settings)
    library = world.get_blueprint_library()
    points = world.get_map().get_spawn_points()
    rng.shuffle(points)

    blueprint = library.find("vehicle.lincoln.mkz_2020")
    blueprint.set_attribute("role_name", "hero")
    hero = next(car for car in (world.try_spawn_actor(blueprint, p) for p in points) if car)
    world.tick()
    cars = [hero]
    models = [b for b in library.filter("vehicle.*") if int(b.get_attribute("number_of_wheels")) == 4]
    for point in points[1:25]:
        car = world.try_spawn_actor(rng.choice(models), point)
        if car:
            cars.append(car)
    for car in cars:
        car.apply_control(carla.VehicleControl(throttle=0.5, steer=rng.uniform(-0.3, 0.3)))

    for _ in range(4):  # new cameras of random kinds and sizes
        cameras = []
        for k in range(rng.randint(1, 5)):
            blueprint = library.find("sensor.camera." + rng.choice(SENSORS))
            blueprint.set_attribute("image_size_x", str(rng.choice([128, 400, 800, 1280])))
            blueprint.set_attribute("image_size_y", str(rng.choice([96, 300, 600, 720])))
            pose = carla.Transform(carla.Location(x=1, z=2.5 + k), carla.Rotation(yaw=rng.uniform(0, 360)))
            camera = world.spawn_actor(blueprint, pose, attach_to=hero)
            camera.listen(lambda _: None)
            cameras.append(camera)
        for _ in range(30):
            world.tick()
        for camera in cameras:
            camera.stop()
            camera.destroy()
    for car in cars:
        car.destroy()
    settings.synchronous_mode, settings.fixed_delta_seconds = False, None
    world.apply_settings(settings)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--port", type=int, default=2000)
    parser.add_argument("--minutes", type=float, default=15)
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument("--maps", nargs="+", default=MAPS)
    args = parser.parse_args()
    client = carla.Client("127.0.0.1", args.port)
    client.set_timeout(300)
    rng = random.Random(args.seed)
    end, done = time.monotonic() + 60 * args.minutes, 0
    while time.monotonic() < end:
        one_map(client, args.maps[done % len(args.maps)], rng)
        done += 1
        print(f"{done} maps", flush=True)
    print(f"PASS {done} map changes")


if __name__ == "__main__":
    main()
