"""Deterministic RNG. Only random.Random(seed) is used anywhere, and nothing
iterates a set where the order would change the output."""
import random
import zlib


class Rng:
    def __init__(self, seed):
        self.r = random.Random(int(seed))

    def random(self):
        return self.r.random()

    def uniform(self, a, b):
        return self.r.uniform(a, b)

    def randint(self, a, b):
        return self.r.randint(a, b)

    def choice(self, seq):
        return self.r.choice(list(seq))

    def shuffle(self, seq):
        seq = list(seq)
        self.r.shuffle(seq)
        return seq

    def chance(self, p):
        return self.r.random() < p

    def weighted(self, pairs):
        """pairs: list of (item, weight)."""
        total = sum(w for _, w in pairs)
        if total <= 0:
            return pairs[0][0]
        x = self.r.random() * total
        for item, w in pairs:
            x -= w
            if x <= 0:
                return item
        return pairs[-1][0]

    def sub(self, tag):
        """Independent child generator: adding a feature does not reshuffle the others."""
        return Rng(self.r.randint(0, 2 ** 31 - 1) ^ (zlib.crc32(tag.encode()) & 0x7FFFFFFF))
