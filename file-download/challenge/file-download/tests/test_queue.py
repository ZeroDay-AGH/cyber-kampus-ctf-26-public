from fdd.queue import DownloadQueue


def test_fifo():
    q = DownloadQueue()
    q.add("a")
    q.add("b")
    assert q.pop() == "a"
    assert len(q) == 1
