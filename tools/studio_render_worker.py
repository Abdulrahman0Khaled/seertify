#!/usr/bin/env python3
"""Run the private local render scheduler independently of HTTP workers."""
import argparse
import json
import os
from pathlib import Path
import signal
import sys
import threading

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from studio_render_queue import RenderQueue


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root",default=os.environ.get("STUDIO_RENDER_ROOT",".runtime/studio-renders"))
    parser.add_argument("--workers",type=int,default=int(os.environ.get("STUDIO_RENDER_WORKERS","2")))
    parser.add_argument("--status",action="store_true",help="Private operational aggregate; does not print document content")
    parser.add_argument("--set-worker-limit",type=int,help="Explicitly change the shared global concurrency limit")
    args=parser.parse_args()
    queue=RenderQueue(args.root,workers=args.workers,autostart=False)
    try:
        if args.set_worker_limit is not None:
            queue.configure_workers(args.set_worker_limit)
        if args.status or args.set_worker_limit is not None:
            print(json.dumps(queue.metrics(),sort_keys=True));return
        stopped=threading.Event()
        for signum in (signal.SIGINT,signal.SIGTERM):
            signal.signal(signum,lambda *_:stopped.set())
        queue.start()
        while not stopped.wait(1):
            pass
    finally:
        queue.close()


if __name__=="__main__":
    main()
