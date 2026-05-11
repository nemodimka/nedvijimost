from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import numpy as np
from sklearn.linear_model import LinearRegression


@dataclass
class PriceModel:
    model: LinearRegression
    district_to_idx: dict[str, int]

    def _vec(self, area_m2: float, floor: int | None, district: str | None):
        floor_val = float(floor or 0)
        area_val = float(area_m2 or 0)
        d = (district or "").strip().lower()
        one_hot = np.zeros(len(self.district_to_idx), dtype=float)
        if d in self.district_to_idx:
            one_hot[self.district_to_idx[d]] = 1.0
        return np.concatenate(([area_val, floor_val], one_hot)).reshape(1, -1)

    def predict(self, area_m2: float, floor: int | None, district: str | None) -> int:
        x = self._vec(area_m2=area_m2, floor=floor, district=district)
        y = self.model.predict(x)[0]
        return int(max(0, round(float(y))))


def train_price_model_from_properties(properties: list[dict[str, Any]]) -> PriceModel | None:
    rows = []
    ys = []
    districts = []

    for p in properties:
        price = p.get("price")
        area = p.get("area_m2")
        if not isinstance(price, (int, float)) or not isinstance(area, (int, float)):
            continue
        districts.append((p.get("district") or "").strip().lower())

    uniq = sorted({d for d in districts if d})
    district_to_idx = {d: i for i, d in enumerate(uniq)}

    for p in properties:
        price = p.get("price")
        area = p.get("area_m2")
        floor = p.get("floor", 0)
        if not isinstance(price, (int, float)) or not isinstance(area, (int, float)):
            continue

        d = (p.get("district") or "").strip().lower()
        one_hot = np.zeros(len(district_to_idx), dtype=float)
        if d in district_to_idx:
            one_hot[district_to_idx[d]] = 1.0
        x = np.concatenate(([float(area), float(floor or 0)], one_hot))
        rows.append(x)
        ys.append(float(price))

    if len(rows) < 2:
        return None

    X = np.vstack(rows)
    y = np.array(ys, dtype=float)
    model = LinearRegression()
    model.fit(X, y)
    return PriceModel(model=model, district_to_idx=district_to_idx)

