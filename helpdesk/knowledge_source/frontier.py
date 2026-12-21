import heapq

from helpdesk.knowledge_source.scope import normalize_url


class CrawlFrontier:
    """The queue of a link-following crawl: shallowest first, then the order found."""

    def __init__(self):
        self.queue: list[tuple[int, int, str]] = []
        self.queued: set[str] = set()
        self.visited: set[str] = set()
        self.pages_read = 0

    def add(self, urls: list[str], depth: int):
        for url in urls:
            key = normalize_url(url)
            if key in self.visited or key in self.queued:
                continue
            heapq.heappush(self.queue, (depth, len(self.queued), url))
            self.queued.add(key)

    @property
    def pages_found(self) -> int:
        """Pages read or still queued. A redirect and the page it leads to are one."""
        return self.pages_read + len(self.queued - self.visited)

    def pop(self) -> tuple[str, int] | None:
        while self.queue:
            depth, _order, url = heapq.heappop(self.queue)
            if normalize_url(url) not in self.visited:
                return url, depth
        return None

    def visit(self, url: str, final_url: str) -> bool:
        """Marks a page read; False when a redirect led to a page already read."""
        final_url = normalize_url(final_url)
        is_new = final_url not in self.visited
        self.visited.update((normalize_url(url), final_url))
        self.pages_read += is_new
        return is_new
