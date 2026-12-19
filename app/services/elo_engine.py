import time
from collections import defaultdict

from sqlalchemy import select, delete
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.result import Result
from app.models.race import Race
from app.models.constructor import Constructor
from app.models.elo import ConstructorElo

INITIAL_ELO = 1500.0
K_FACTOR = 32.0

# Results only change when you reseed, so the answer is cached for an hour.
_CACHE = {"at": 0.0, "data": None}
CACHE_TTL_SECONDS = 3600


def expected_score(rating_a: float, rating_b: float) -> float:
    return 1.0 / (1.0 + 10 ** ((rating_b - rating_a) / 400.0))


def update_elo(rating: float, expected: float, actual: float, k: float = K_FACTOR) -> float:
    return round(rating + k * (actual - expected), 4)


async def compute_constructor_elo(db: AsyncSession, persist: bool = False) -> dict:
    if not persist and _CACHE["data"] and time.time() - _CACHE["at"] < CACHE_TTL_SECONDS:
        return _CACHE["data"]

    races = (await db.execute(select(Race).order_by(Race.season, Race.round))).scalars().all()
    constructors = (await db.execute(select(Constructor))).scalars().all()

    # One query for all results instead of one query per race
    all_results = (await db.execute(
        select(Result).where(Result.position != None).order_by(Result.race_id, Result.position)
    )).scalars().all()
    results_by_race = defaultdict(list)
    for r in all_results:
        results_by_race[r.race_id].append(r)

    ratings = {c.id: INITIAL_ELO for c in constructors}
    raced = set()
    history = []

    for race in races:
        results = results_by_race.get(race.id, [])
        if len(results) < 2:
            continue

        constructor_positions = {}
        for r in results:
            constructor_positions.setdefault(r.constructor_id, r.position)

        constructor_list = sorted(constructor_positions.items(), key=lambda x: x[1])
        raced.update(cid for cid, _ in constructor_list)

        updates = {cid: ratings.get(cid, INITIAL_ELO) for cid, _ in constructor_list}

        for i in range(len(constructor_list)):
            for j in range(i + 1, len(constructor_list)):
                cid_a, pos_a = constructor_list[i]
                cid_b, pos_b = constructor_list[j]

                rating_a = ratings.get(cid_a, INITIAL_ELO)
                rating_b = ratings.get(cid_b, INITIAL_ELO)

                actual_a = 1.0 if pos_a < pos_b else 0.0
                actual_b = 1.0 - actual_a

                updates[cid_a] += K_FACTOR * (actual_a - expected_score(rating_a, rating_b))
                updates[cid_b] += K_FACTOR * (actual_b - expected_score(rating_b, rating_a))

        for cid, new_rating in updates.items():
            old_rating = ratings.get(cid, INITIAL_ELO)
            history.append(ConstructorElo(
                constructor_id=cid,
                race_id=race.id,
                elo_before=round(old_rating, 2),
                elo_after=round(new_rating, 2),
                date=race.date or f"{race.season}-01-01",
            ))
            ratings[cid] = new_rating

    # Only writes to the database when explicitly asked, never on a web request
    if persist:
        await db.execute(delete(ConstructorElo))
        db.add_all(history)
        await db.commit()

    constructor_map = {c.id: c.name for c in constructors}
    data = {
        "ratings": sorted(
            [{"constructor": constructor_map.get(cid, "Unknown"),
              "constructor_id": cid,
              "elo": round(rating, 2)}
             for cid, rating in ratings.items() if cid in raced],
            key=lambda x: x["elo"],
            reverse=True,
        )
    }
    _CACHE.update(at=time.time(), data=data)
    return data
def clear_elo_cache() -> None:
    _CACHE.update(at=0.0, data=None)