
"""The pending download queue."""

from youmudow.domain.models import Video
from youmudow.services.download_queue import DownloadQueue


def test_a_url_already_active_is_not_queued_again():

    queue = DownloadQueue()
    active = Video(title="a", url="https://x.test/a")

    assert queue.add_if_new(Video(title="a", url="https://x.test/a"), [active]) is False
    assert queue.is_empty()
