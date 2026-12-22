"""Run a call into XGBoost on a thread that ends with the call."""

import asyncio
from concurrent.futures import ThreadPoolExecutor


async def in_own_thread(fn, /, *args):
    """
    asyncio.to_thread, on a thread of its own instead of one from the pool.

    Use it for anything that asks a booster for a result.  XGBoost keeps the
    last result it returned — a prediction, a serialised model, an attribute —
    in a map that belongs to the calling thread, one entry per model
    (LearnerAPIThreadLocalStore in src/learner.cc).  Destroying a model removes
    the entry only from the map of the thread that destroys it.  Every other
    thread keeps its copy until that thread exits, or until a new model happens
    to land on the old one's address.  asyncio's pool threads and the event loop
    never exit, and a model is replaced up to every five minutes, so a retired
    one could leave ~0.3 MB of JSON on the event loop and a 162 KB map on each of
    six pool threads: at most ~60 MB a day on the live node.  How much of that
    really built up there is not known.  Windows reuses addresses so readily that
    367 models in a row needed 19; nobody has counted on Linux.  A thread that
    ends takes its map with it, so the question goes away.
    """
    pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="xgb")
    try:
        return await asyncio.get_running_loop().run_in_executor(pool, fn, *args)
    finally:
        # Not waited for: a cancelled caller (the retrain timeout) leaves the
        # job to finish and its thread to end by itself, as to_thread would.
        pool.shutdown(wait=False)
