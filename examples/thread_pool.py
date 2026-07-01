# SPDX-FileCopyrightText: Javier Escalada Gómez
# SPDX-License-Identifier: BSD-3-Clause-Clear

import random
import time
from collections.abc import Callable
from concurrent.futures import Future, ThreadPoolExecutor
from enum import Enum, auto
from threading import Event, Lock

from ansi_footer import (
    DarkStyle,
    Footer,
    GroupAll,
    GroupEtaMode,
    LightStyle,
    Progress,
    has_dark_background,
)

from _style_argument import explicit_style_from_name, parse_style_argument

################################################################################
# region Types
###


class TaskOutcome(Enum):
    SUCCESS = auto()
    FAILURE = auto()
    INTERRUPTED = auto()


OnProgress = Callable[[], None]
Log = Callable[[str], None]
TaskRun = Callable[[], TaskOutcome]

# endregion
################################################################################
# region Task
###


def task_with_limit(
    name: str,
    total: int,
    stop_event: Event,
    on_progress: OnProgress,
    log: Log,
) -> TaskOutcome:
    for _ in range(total):
        if stop_event.wait(random.uniform(0.01, 0.1)):
            log(f"{name} interrupted from outside")
            return TaskOutcome.INTERRUPTED

        if random.random() < 0.3:
            log(f"Message from {name}")
        if random.random() < 0.007:
            log(f"{name} failed, propagating failure to other tasks")
            return TaskOutcome.FAILURE
        on_progress()
    log(f"{name} finished successfully")
    return TaskOutcome.SUCCESS


# endregion
################################################################################
# region Main
###


def _make_task(
    name: str,
    total: int,
    stop_event: Event,
    output_lock: Lock,
) -> tuple[TaskRun, Progress]:
    progress = Progress(label=name, total=total, unit="steps")

    def on_progress() -> None:
        progress.advance()

    def log(message: str) -> None:
        with output_lock:
            print(message)

    def task() -> TaskOutcome:
        return task_with_limit(name, total, stop_event, on_progress, log)

    return task, progress


def _run_task(task: tuple[TaskRun, Progress]) -> TaskOutcome:
    run, progress = task

    try:
        outcome = run()
    except Exception:
        progress.finish_as_failure()
        raise

    if outcome is TaskOutcome.SUCCESS:
        progress.finish_as_success()
    elif outcome is TaskOutcome.FAILURE:
        progress.finish_as_failure()
    else:
        progress.finish_as_interrupted()
    return outcome


def _run_until_failure(
    *tasks: tuple[TaskRun, Progress],
    stop_event: Event,
    group: GroupAll,
    footer: Footer,
    output_lock: Lock,
) -> bool:
    failed = False

    with ThreadPoolExecutor(max_workers=len(tasks)) as pool:
        futures: set[Future[TaskOutcome]] = {
            pool.submit(_run_task, task) for task in tasks
        }

        while futures:
            for future in list(futures):
                if not future.done():
                    continue

                futures.remove(future)
                try:
                    outcome = future.result()
                except Exception:
                    outcome = TaskOutcome.FAILURE

                if outcome is TaskOutcome.FAILURE:
                    failed = True
                    stop_event.set()
                elif outcome is TaskOutcome.INTERRUPTED:
                    failed = True

            group.update(f"Running {len(futures)} tasks")
            with output_lock:
                footer.set_title(f"{len(futures)} tasks remaining")
                footer.render()
            time.sleep(0.1)

    if failed:
        group.update("Some tasks failed")
    else:
        group.update("All tasks complete!")
    group.finish()
    with output_lock:
        footer.set_title("0 tasks remaining")
        footer.render()
    return not failed


def main() -> None:
    style_name = parse_style_argument("Run parallel progress tasks.")
    if style_name == "auto":
        if has_dark_background():
            style = DarkStyle()
            print("Using DarkStyle.")
        else:
            style = LightStyle()
            print("Using LightStyle.")
    else:
        style = explicit_style_from_name(style_name)

    group = GroupAll("Starting", eta_mode=GroupEtaMode.PARALLEL)

    print("Starting tasks...")
    output_lock = Lock()
    stop_event = Event()

    with Footer(clear_on_exit=False, style=style) as footer:
        footer.add(group)
        tasks = (
            _make_task("Task 1", 50, stop_event, output_lock),
            _make_task("Task 2", 50, stop_event, output_lock),
            _make_task("Task 3", 50, stop_event, output_lock),
        )
        for _, progress in tasks:
            group.add(progress)

        _run_until_failure(
            *tasks,
            stop_event=stop_event,
            group=group,
            footer=footer,
            output_lock=output_lock,
        )


# endregion
################################################################################

if __name__ == "__main__":
    main()
