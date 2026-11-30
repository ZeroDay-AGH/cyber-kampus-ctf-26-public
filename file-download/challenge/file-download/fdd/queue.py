from collections import deque


class DownloadQueue:
    def __init__(self):
        self._q = deque()

    def add(self, url):
        self._q.append(url)

    def pop(self):
        return self._q.popleft() if self._q else None

    def __len__(self):
        return len(self._q)
