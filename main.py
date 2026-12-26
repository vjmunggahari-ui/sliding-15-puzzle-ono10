#!/usr/bin/env python3
"""Exact fastest solver for the 4x4 sliding 15-puzzle.

Method: A* search guided by an additive (disjoint) pattern-database
heuristic.  The fifteen tiles are split into three disjoint groups of
five:

    (1, 2, 3, 5, 6)   (4, 7, 8, 11, 12)   (9, 10, 13, 14, 15)

For each group, table.txt holds a precomputed table giving, for every
placement of that group's five tiles, the fewest moves of those tiles
that bring them all home (other tiles and the blank are ignored in the
abstraction, so a group tile may slide into any adjacent cell not held
by another tile of the group).  Every real move slides exactly one
tile, so it is counted by exactly one group; the sum of the three
table values therefore never exceeds the true number of moves still
needed.  That makes the summed heuristic admissible, and A* with an
admissible heuristic returns a proven minimum: the search only stops
once the solved board is reached with a cost no frontier board can
beat.

Each table is indexed directly by the five tile positions packed as
nibbles (16**5 entries, one byte each).  The three tables are stored
concatenated, LZMA-compressed and base64-encoded as text in table.txt
and unpacked once per run, however many boards the input holds.
During the search the three packed indices travel with each frontier
board, so a move updates only the moved tile's group index and one
table lookup gives the new heuristic value.

Input:  /input/<id>.in  (the only file in /input), holding 1 to 14
        boards back to back, each 4 lines of 4 space-separated
        integers 0..15 (0 is the blank).  If /input is absent or
        empty, boards are read from standard input instead, which is
        how the brief's sample is checked locally.
Output: /output/<id>.out with one line per board: the minimum number
        of single-tile slides to reach
            1  2  3  4
            5  6  7  8
            9 10 11 12
           13 14 15  0
        (or standard output in the local-sample fallback).
"""

import base64
import heapq
import lzma
import os
import sys

GROUPS = ((1, 2, 3, 5, 6), (4, 7, 8, 11, 12), (9, 10, 13, 14, 15))

# Neighbours of each cell, as (cell, 4 * cell) pairs; the second item is
# the bit shift of that cell in a board packed four bits per cell.
NEIGHBOURS = []
for _cell in range(16):
    _row, _col = divmod(_cell, 4)
    _ns = []
    for _dr, _dc in ((-1, 0), (1, 0), (0, -1), (0, 1)):
        _nr, _nc = _row + _dr, _col + _dc
        if 0 <= _nr < 4 and 0 <= _nc < 4:
            _n = _nr * 4 + _nc
            _ns.append((_n, 4 * _n))
    NEIGHBOURS.append(tuple(_ns))
NEIGHBOURS = tuple(NEIGHBOURS)

# Per tile: which group it belongs to, the nibble shift of its position
# inside that group's packed table index, and (filled in once the
# tables are unpacked) the table itself.
TILE_GROUP = [0] * 16
TILE_SHIFT = [0] * 16
for _gi, _group in enumerate(GROUPS):
    for _slot, _tile in enumerate(_group):
        TILE_GROUP[_tile] = _gi
        TILE_SHIFT[_tile] = 4 * (len(_group) - 1 - _slot)
TILE_GROUP = bytes(TILE_GROUP)
TILE_SHIFT = bytes(TILE_SHIFT)


def load_tables():
    """Unpack the three pattern tables from table.txt beside this file."""
    here = os.path.dirname(os.path.abspath(__file__))
    with open(os.path.join(here, "table.txt"), "rb") as fh:
        packed = base64.b64decode(fh.read())
    raw = lzma.decompress(packed)
    size = 16 ** 5
    tables = (raw[:size], raw[size:2 * size], raw[2 * size:3 * size])
    tile_table = [tables[TILE_GROUP[t]] for t in range(16)]
    return tables, tile_table


TABLES, TILE_TABLE = load_tables()
# Bit shift of each tile's group index inside the single packed integer
# that carries all three group indices with a frontier board.
GROUP_SHIFT = [20 * TILE_GROUP[t] for t in range(16)]


def solve(board):
    """Minimum number of slides that solves one board (list of 16 ints)."""
    pos = [0] * 16
    for cell, tile in enumerate(board):
        pos[tile] = cell
    indices = []
    heuristic = 0
    for group, table in zip(GROUPS, TABLES):
        index = 0
        for tile in group:
            index = (index << 4) | pos[tile]
        indices.append(index)
        heuristic += table[index]
    if heuristic == 0:
        return 0
    state = 0
    for cell, tile in enumerate(board):
        state |= tile << (4 * cell)
    blank = pos[0]
    packed = indices[0] | (indices[1] << 20) | (indices[2] << 40)

    # Frontier entries: (f, -g, state, blank, previous blank, h, packed
    # group indices).  Ordering by f then by larger g first expands the
    # boards closest to the goal among those with the smallest f.
    heap = [(heuristic, 0, state, blank, 16, heuristic, packed)]
    best_g = {state: 0}
    push = heapq.heappush
    pop = heapq.heappop
    neighbours = NEIGHBOURS
    tile_table = TILE_TABLE
    tile_shift = TILE_SHIFT
    group_shift = GROUP_SHIFT
    while heap:
        _f, neg_g, state, blank, prev_blank, h, packed = pop(heap)
        g = -neg_g
        if best_g.get(state, 999) < g:
            continue  # stale entry; this board was reached more cheaply
        if h == 0:
            return g
        next_g = g + 1
        blank_shift = 4 * blank
        for cell, cell_shift in neighbours[blank]:
            if cell == prev_blank:
                continue  # sliding the same tile straight back
            tile = (state >> cell_shift) & 15
            table = tile_table[tile]
            gshift = group_shift[tile]
            old_index = (packed >> gshift) & 0xFFFFF
            delta = (blank - cell) << tile_shift[tile]
            new_index = old_index + delta
            new_h = h + table[new_index] - table[old_index]
            new_state = state ^ (tile << blank_shift) ^ (tile << cell_shift)
            if best_g.get(new_state, 999) <= next_g:
                continue
            best_g[new_state] = next_g
            if new_h == 0 and (not heap or heap[0][0] >= next_g):
                # Solved, and no frontier board can lead to a shorter
                # solution: every solution through the frontier costs
                # at least the smallest f still in the heap.
                return next_g
            push(heap, (next_g + new_h, -next_g, new_state, cell, blank,
                        new_h, packed + (delta << gshift)))
    raise ValueError("board cannot be solved")


def main():
    in_dir = "/input"
    names = []
    if os.path.isdir(in_dir):
        names = [n for n in os.listdir(in_dir) if n.endswith(".in")]
    if names:
        name = names[0]
        with open(os.path.join(in_dir, name), "rb") as fh:
            data = fh.read()
    else:
        name = None
        data = sys.stdin.buffer.read()
    numbers = list(map(int, data.split()))
    answers = []
    for start in range(0, len(numbers) - 15, 16):
        answers.append(str(solve(numbers[start:start + 16])))
    out = ("\n".join(answers) + "\n") if answers else ""
    if name is not None:
        os.makedirs("/output", exist_ok=True)
        out_name = name[:-3] + ".out"
        with open(os.path.join("/output", out_name), "w",
                  encoding="utf-8", newline="\n") as fh:
            fh.write(out)
    else:
        sys.stdout.write(out)


if __name__ == "__main__":
    main()
