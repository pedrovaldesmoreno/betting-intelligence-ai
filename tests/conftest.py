from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "tools"))
sys.path.insert(0, str(ROOT / ".claude" / "skills" / "odds-and-value" / "scripts"))


import pytest  # noqa: E402


@pytest.fixture(scope="session")
def synthetic_world(tmp_path_factory):
    """Liga sintética, modelo ajustado y ficheros de entrada (compartidos entre tests)."""
    from datetime import datetime, timedelta

    from betintel import synthetic
    from betintel.models.dixon_coles import fit_dixon_coles

    params = synthetic.true_params()
    hist = synthetic.simulate_history(params)
    day = (hist["date"].max() + timedelta(days=7)).date()
    model = fit_dixon_coles(hist["home"].tolist(), hist["away"].tolist(), hist["hg"].tolist(),
                            hist["ag"].tolist(), [d.date() for d in hist["date"]], as_of=day,
                            meta={"sources": ["sintético"], "fitted_at": f"{day.isoformat()}T09:00:00+01:00"})
    out = tmp_path_factory.mktemp("world")
    fx, od = synthetic.write_inputs(params, out, day)
    now = datetime.combine(day, datetime.min.time(), synthetic.TZ).replace(hour=10, minute=15)
    return {"params": params, "hist": hist, "model": model, "fixtures": fx, "odds": od, "now": now, "day": day,
            "dir": out}
