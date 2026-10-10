import argparse
import asyncio
import sys

import httpx


async def _gate(args: argparse.Namespace) -> int:
    headers = {"Authorization": f"Bearer {args.token}"}
    async with httpx.AsyncClient(timeout=30) as client:
        deadline = args.timeout
        status = "pending"
        while deadline > 0:
            response = await client.get(
                f"{args.base_url}/api/v1/teams/{args.team_id}/evaluations/{args.run_id}",
                headers=headers,
            )
            response.raise_for_status()
            status = response.json()["status"]
            if status in {"completed", "failed", "cancelled"}:
                break
            await asyncio.sleep(2)
            deadline -= 2
        if status != "completed":
            print(f"Evaluation did not complete: {status}")
            return 1
        report = await client.get(
            f"{args.base_url}/api/v1/teams/{args.team_id}/evaluations/{args.run_id}/report",
            headers=headers,
        )
        report.raise_for_status()
        body = report.json()
        gate = body["release_gate"]
        print(
            {
                "overall_success_rate": body.get("overall_success_rate"),
                "passed": gate.get("passed"),
                "reasons": gate.get("reasons"),
            }
        )
        if args.min_success is not None:
            rate = body.get("overall_success_rate")
            if rate is None or rate < args.min_success:
                print("Overall success is below the CI threshold")
                return 1
        return 0 if gate.get("passed") else 1


def main() -> None:
    parser = argparse.ArgumentParser(description="Evalastra CI release gate")
    sub = parser.add_subparsers(dest="command", required=True)
    gate = sub.add_parser("gate")
    gate.add_argument("--base-url", required=True)
    gate.add_argument("--token", required=True)
    gate.add_argument("--team-id", required=True)
    gate.add_argument("--run-id", required=True)
    gate.add_argument("--timeout", type=int, default=300)
    gate.add_argument("--min-success", type=float, default=None)
    args = parser.parse_args()
    if args.command == "gate":
        sys.exit(asyncio.run(_gate(args)))


if __name__ == "__main__":
    main()
