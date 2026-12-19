import asyncio
import httpx
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import async_sessionmaker
from app.database import engine
from app.models.driver import Driver
from app.models.stint import TyreStint

Session = async_sessionmaker(engine, expire_on_commit=False)
BAD_CODES = {"", "\\N", "None"}

async def fetch_list(client, url, retries=3):
    for _ in range(retries):
        try:
            data = (await client.get(url, timeout=30)).json()
            if isinstance(data, list):
                return data
        except Exception:
            pass
        await asyncio.sleep(2)
    return []

async def main():
    async with Session() as db:
        drivers = (await db.execute(select(Driver))).scalars().all()
        by_code = {d.code.upper(): d.id for d in drivers if d.code and d.code not in BAD_CODES}
        keys = (await db.execute(select(TyreStint.session_key).distinct())).scalars().all()

        async with httpx.AsyncClient() as client:
            for sk in keys:
                roster = await fetch_list(client, f"https://api.openf1.org/v1/drivers?session_key={sk}")
                updated = 0
                for d in roster:
                    code = (d.get("name_acronym") or "").upper()
                    num = d.get("driver_number")
                    driver_id = by_code.get(code)
                    if driver_id is None:
                        print(f"  ? session {sk}: no DB driver for {code} (#{num})")
                        continue
                    res = await db.execute(
                        update(TyreStint)
                        .where(TyreStint.session_key == sk, TyreStint.driver_number == num)
                        .values(driver_id=driver_id)
                    )
                    updated += res.rowcount or 0
                await db.commit()
                print(f"session {sk}: {updated} stints linked")
                await asyncio.sleep(0.4)

asyncio.run(main())