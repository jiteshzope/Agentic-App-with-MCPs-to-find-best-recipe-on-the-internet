import argparse
import asyncio
import os
import re
import sys

from dotenv import load_dotenv
from pydantic import BaseModel

from agents import Agent, Runner, trace
from agents.exceptions import MaxTurnsExceeded
from agents.mcp import MCPServerStdio

load_dotenv(override=True)

SANDBOX_PATH = os.path.abspath(os.path.join(os.getcwd(), "sandbox"))
MEMORY_PATH = os.path.join(SANDBOX_PATH, "memory.json")

DEFAULT_DISH = "Chicken Biryani"
DEFAULT_MAX_TURNS = 20


class Ingredient(BaseModel):
    quantity: str
    item: str


class Recipe(BaseModel):
    """What the agent must hand back. Rendering is our job, not the model's."""

    title: str
    source_url: str
    servings: str
    total_time: str
    ingredients: list[Ingredient]
    steps: list[str]
    notes: list[str]


INSTRUCTIONS = """
You research recipes on the internet and return them as structured data.

Before browsing, check your memory for the dish: if you have already researched
it, reuse what you know instead of starting from scratch. Also list the sandbox
folder to see whether a write-up already exists.

When browsing: accept cookies and navigate pop-ups as needed. If one website
isn't fruitful, try another. Be persistent, trying different options and sites.

Prefer a single well-reviewed source over stitching several together, and record
the URL you actually used. Quantities should keep their original units.

When you are done, store what you learned in memory so the next run is cheaper,
then return the recipe. Do not write the final markdown file yourself - return
the structured recipe and it will be rendered for you.
"""

TASK_TEMPLATE = "Find a great recipe for {dish} and return it as a structured recipe."


def render_markdown(recipe: Recipe) -> str:
    """Deterministic rendering, so every run produces the same shape of document."""
    lines = [
        f"# {recipe.title}",
        "",
        f"- **Servings:** {recipe.servings}",
        f"- **Total time:** {recipe.total_time}",
        f"- **Source:** <{recipe.source_url}>",
        "",
        "## Ingredients",
        "",
    ]
    lines += [f"- {ing.quantity} {ing.item}".strip() for ing in recipe.ingredients]
    lines += ["", "## Method", ""]
    lines += [f"{n}. {step}" for n, step in enumerate(recipe.steps, start=1)]
    if recipe.notes:
        lines += ["", "## Notes", ""]
        lines += [f"- {note}" for note in recipe.notes]
    lines.append("")
    return "\n".join(lines)


def write_markdown(recipe: Recipe, out_path: str) -> None:
    os.makedirs(os.path.dirname(os.path.abspath(out_path)), exist_ok=True)
    with open(out_path, "w", encoding="utf-8") as handle:
        handle.write(render_markdown(recipe))


def slugify(text: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
    return slug or "recipe"


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Research a recipe with a browser + filesystem + memory agent."
    )
    parser.add_argument(
        "dish",
        nargs="*",
        help=f"dish to research, e.g. 'Chicken Biryani' (default: {DEFAULT_DISH})",
    )
    parser.add_argument(
        "--max-turns",
        type=int,
        default=DEFAULT_MAX_TURNS,
        help=f"how many agent turns to allow before giving up (default: {DEFAULT_MAX_TURNS})",
    )
    parser.add_argument(
        "--out",
        help="where to write the markdown (default: sandbox/<dish>.md)",
    )
    return parser.parse_args()


async def research(dish: str, max_turns: int) -> Recipe | None:
    """Returns the recipe, or None if the agent ran out of turns."""
    files_params = {
        "command": "npx",
        "args": ["-y", "@modelcontextprotocol/server-filesystem", SANDBOX_PATH],
    }
    playwright_params = {"command": "npx", "args": ["@playwright/mcp@latest"]}
    memory_params = {
        "command": "npx",
        "args": ["-y", "@modelcontextprotocol/server-memory"],
        # Merged rather than replaced: the child still needs PATH to find npx.
        "env": {**os.environ, "MEMORY_FILE_PATH": MEMORY_PATH},
    }

    async with (
        MCPServerStdio(params=files_params, client_session_timeout_seconds=60) as files,
        MCPServerStdio(params=playwright_params, client_session_timeout_seconds=60) as browser,
        MCPServerStdio(params=memory_params, client_session_timeout_seconds=60) as memory,
    ):
        agent = Agent(
            name="recipe-researcher",
            instructions=INSTRUCTIONS,
            model="gpt-5.4-mini",
            mcp_servers=[files, browser, memory],
            output_type=Recipe,
        )
        with trace("recipe-research"):
            try:
                result = await Runner.run(
                    agent, TASK_TEMPLATE.format(dish=dish), max_turns=max_turns
                )
            except MaxTurnsExceeded:
                return None
    return result.final_output


async def main() -> int:
    args = parse_args()
    dish = " ".join(args.dish).strip() or DEFAULT_DISH
    os.makedirs(SANDBOX_PATH, exist_ok=True)

    print(f"Researching {dish} (up to {args.max_turns} turns)...")
    recipe = await research(dish, args.max_turns)

    if recipe is None:
        print(
            f"Gave up after {args.max_turns} turns without a complete recipe.\n"
            f"Retry with a larger budget (--max-turns {args.max_turns * 2}) "
            f"or a more specific dish name.",
            file=sys.stderr,
        )
        return 1

    out_path = args.out or os.path.join(SANDBOX_PATH, f"{slugify(dish)}.md")
    write_markdown(recipe, out_path)

    print(
        f"\n{recipe.title} - {len(recipe.ingredients)} ingredients, "
        f"{len(recipe.steps)} steps, {recipe.total_time}"
    )
    print(f"Source: {recipe.source_url}")
    print(f"Written to {out_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
