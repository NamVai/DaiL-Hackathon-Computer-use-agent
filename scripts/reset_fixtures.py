from pathlib import Path

from sandbox_docker.seed_fixtures import seed


def main() -> int:
    marker = Path.home() / ".fixtures_seeded"
    marker.unlink(missing_ok=True)
    seed()
    print("PASS: fixtures reset")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
