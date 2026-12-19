from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, func
from app.models.pitstop import PitStop
from app.models.result import Result
from app.models.race import Race
from app.models.stint import TyreStint

async def calculate_pit_window(
    db: AsyncSession,
    race_id: int,
    driver_id: int
) -> dict:
    race = await db.get(Race, race_id)
    if not race:
        return {"error": "Race not found"}

    stops_result = await db.execute(
        select(PitStop)
        .where(PitStop.race_id == race_id)
        .where(PitStop.driver_id == driver_id)
        .order_by(PitStop.lap)
    )
    stops = stops_result.scalars().all()

    stints_result = await db.execute(
        select(TyreStint)
        .where(TyreStint.race_id == race_id)
        .where(TyreStint.driver_id == driver_id)
        .order_by(TyreStint.stint_number)
    )
    stints = stints_result.scalars().all()

    circuit_races_result = await db.execute(
        select(Race.id).where(Race.circuit_id == race.circuit_id)
    )
    circuit_race_ids = [r[0] for r in circuit_races_result.all()]

    avg_stop_result = await db.execute(
        select(func.avg(PitStop.duration_seconds))
        .where(PitStop.race_id.in_(circuit_race_ids))
        .where(PitStop.duration_seconds != None)
        .where(PitStop.duration_seconds < 60)
    )
    avg_pit_duration = avg_stop_result.scalar() or 25.0

    driver_result = await db.execute(
        select(Result)
        .where(Result.race_id == race_id)
        .where(Result.driver_id == driver_id)
    )
    result = driver_result.scalars().first()
    total_laps = result.laps if result and result.laps else 50

    degradation_windows = {
        "SOFT": 20, "MEDIUM": 30, "HARD": 40,
        "INTERMEDIATE": 25, "WET": 35,
    }

    stint_analysis = []
    recommended_pit_laps = []

    for idx, stint in enumerate(stints):
        compound = (stint.compound or "MEDIUM").upper()
        window = degradation_windows.get(compound, 30)
        optimal_pit = None
        if idx < len(stints) - 1:  # no pit stop after the final stint
            optimal_pit = min((stint.lap_start or 1) + window, total_laps - 5)
            recommended_pit_laps.append(optimal_pit)
        stint_analysis.append({
            "stint_number": stint.stint_number,
            "compound": compound,
            "lap_start": stint.lap_start,
            "lap_end": stint.lap_end,
            "tyre_age_at_start": stint.tyre_age_at_start,
            "optimal_pit_lap": optimal_pit,
            "undercut_lap": max(1, optimal_pit - 3) if optimal_pit else None,
            "degradation_window_laps": window,
        })

    undercut_laps = [max(1, lap - 3) for lap in recommended_pit_laps]
    n_stops = len(stops) if stops else max(len(stints) - 1, 0)
    
    return {
        "race_id": race_id,
        "driver_id": driver_id,
        "circuit": race.name,
        "season": race.season,
        "avg_pit_stop_duration_seconds": round(avg_pit_duration, 3),
        "total_laps": total_laps,
        "actual_pit_stops": [
            {"lap": s.lap, "stop_number": s.stop_number, "duration_seconds": s.duration_seconds}
            for s in stops
        ],
        "stint_analysis": stint_analysis,
        "recommended_pit_laps": recommended_pit_laps,
        "undercut_window_laps": undercut_laps,
        "strategy_summary": (
            f"{n_stops}-stop strategy. Pit windows are estimated from fixed "
            f"compound-life assumptions, not fitted degradation curves."
        ),
        "limitations": [
            "Model uses historical tyre degradation patterns and does not account for live race events",
            "Safety car periods significantly alter optimal pit windows and are not modelled",
            "Weather changes mid-race affecting compound choice are not captured in retrospective analysis",
            "Recommended as pre-race planning tool, not real-time decision support"
        ],
        "data_sources": [
            "Kaggle F1 historical dataset (pit stop durations)",
            "OpenF1 API (tyre stint compounds and tyre age)"
        ]
    }
