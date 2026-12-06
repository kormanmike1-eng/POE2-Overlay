"""Navigation over explicitly observed walkable cells only."""
from collections import deque


def observed_route(walkable, start, goal):
    """Shortest four-connected route, or empty when no observed route exists."""
    if start not in walkable or goal not in walkable:
        return []
    parents = {start: None}
    queue = deque([start])
    while queue:
        x, y = cell = queue.popleft()
        if cell == goal:
            route = []
            while cell is not None:
                route.append(cell)
                cell = parents[cell]
            return route[::-1]
        for neighbor in ((x+1, y), (x-1, y), (x, y+1), (x, y-1)):
            if neighbor in walkable and neighbor not in parents:
                parents[neighbor] = cell
                queue.append(neighbor)
    return []


class Exploration:
    """Session-local observed cells; reset on every confirmed instance change."""

    def __init__(self):
        self.instance = None
        self.walkable = set()
        self.visited = set()

    def reset(self, instance):
        self.instance = instance
        self.walkable.clear()
        self.visited.clear()

    def observe(self, cells, player):
        self.walkable.update(cells)
        if player in self.walkable:
            self.visited.add(player)

    def route(self, start, goal):
        return observed_route(self.walkable, start, goal)
