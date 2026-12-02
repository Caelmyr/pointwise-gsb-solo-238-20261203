"""Dark/empty-cell radiometry in native ADU before angular analysis."""

from dataclasses import dataclass

import numpy as np

from .layers import Layer, Reason, finite_stats, mark
from .native import InputError, float_value


@dataclass(frozen=True)
class Reference:
    level: np.ndarray
    independent_count: np.ndarray
    frames: tuple[str, ...]

    @property
    def support(self):
        return self.independent_count > 0


@dataclass(frozen=True)
class Radiometry:
    capture: object
    dark: Reference
    open: Reference
    span: np.ndarray
    base_flags: np.ndarray
    minimum_open_span: float
    adc_guard: int

    def normalized(self, frame):
        raw = frame.raw.astype(np.float64)
        shape_flags = self.base_flags.copy()
        mark(shape_flags, ~frame.present, Reason.MISSING_FRAME)
        at_floor = raw <= self.capture.code_min + self.adc_guard
        at_ceiling = raw >= self.capture.code_max - self.adc_guard
        mark(shape_flags, frame.present & at_floor, Reason.CODE_AT_FLOOR)
        mark(shape_flags, frame.present & at_ceiling, Reason.CODE_AT_CEILING)
        normalized = np.zeros(raw.shape, dtype=np.float64)
        ok = shape_flags == 0
        np.divide(raw - self.dark.level, self.span, out=normalized, where=ok)
        return normalized, shape_flags

    def predicted_code(self, normalized):
        return self.dark.level + self.span * normalized

    def inspect(self, col, row):
        flags = int(self.base_flags[row, col])
        return {"dark_adu": float(self.dark.level[row, col]) if self.dark.support[row, col] else None,
                "open_adu": float(self.open.level[row, col]) if self.open.support[row, col] else None,
                "span_adu": float(self.span[row, col]) if flags == 0 else None,
                "dark_observations": int(self.dark.independent_count[row, col]),
                "open_observations": int(self.open.independent_count[row, col]),
                "flags": flags}

    def report(self):
        return {"dark_frame_ids": list(self.dark.frames), "open_frame_ids": list(self.open.frames),
                "fully_referenced_pixels": int(np.count_nonzero(self.base_flags == 0)),
                "span_adu": finite_stats(self.span[self.base_flags == 0]),
                "minimum_span_adu": self.minimum_open_span, "adc_guard_adu": self.adc_guard,
                "method":"Per-pixel median of supported independent originals in native detector code."}


def _reference(frames, floor, ceiling, lower_exempt=False):
    values = np.stack([frame.raw for frame in frames]).astype(np.float64)
    supports = np.stack([frame.present for frame in frames])
    admissible = values < ceiling
    if not lower_exempt:
        admissible &= values > floor
    supports &= admissible
    count = supports.sum(axis=0, dtype=np.int16)
    values[~supports] = np.inf
    ranked = np.sort(values, axis=0)
    lo_index = np.maximum(count - 1, 0) // 2
    hi_index = count // 2
    lower = np.take_along_axis(ranked, lo_index[None, ...], axis=0)[0]
    upper = np.take_along_axis(ranked, hi_index[None, ...], axis=0)[0]
    median = np.zeros(count.shape, dtype=np.float64)
    good = count > 0
    median[good] = .5 * (lower[good] + upper[good])
    return Reference(median, count, tuple(frame.spec.id for frame in frames))


def build_radiometry(capture, minimum_open_span=96, adc_guard=3):
    minimum_open_span = float_value(minimum_open_span, "Minimum empty-cell signal span", 2, 40000)
    if type(adc_guard) is not int or not 0 <= adc_guard <= 40:
        raise InputError("ADC guard needs an integer from 0 to 40 ADU.")
    if 2*adc_guard + 4 >= capture.code_max - capture.code_min:
        raise InputError("The ADC guard leaves no usable native code interval.")
    dark = _reference(capture.role("dark"), capture.code_min, capture.code_max-adc_guard,
                      lower_exempt=True)
    opened = _reference(capture.role("open"), capture.code_min+adc_guard, capture.code_max-adc_guard)
    span = opened.level - dark.level
    flags = np.zeros(capture.shape, dtype=np.uint16)
    mark(flags, ~dark.support, Reason.MISSING_DARK)
    mark(flags, ~opened.support, Reason.MISSING_OPEN)
    mark(flags, dark.support & opened.support & (span < minimum_open_span), Reason.LOW_OPEN_SIGNAL)
    return Radiometry(capture, dark, opened, span, flags, minimum_open_span, adc_guard)


def layers(reference, frame):
    corrected, flags = reference.normalized(frame)
    raw_span = reference.capture.code_max - reference.capture.code_min
    return (
        Layer.build("corrected", "Normalized detector response", "fraction", "sequential",
                    corrected, flags, (0, 1)),
        Layer.build("empty-span", "Empty-cell reference signal", "ADU", "gray",
                    reference.span, reference.base_flags, (0, raw_span)),
    )


def _direct_throughput(radiometry, frame):
    correction, flags = radiometry.normalized(frame)
    # Small over-unity excursions cannot be used as a physical transmission fraction.
    mark(flags, (flags == 0) & ((correction <= 0) | (correction > 1.01)), Reason.PHYSICAL_RANGE)
    acceptable = np.clip(correction, 0, 1)
    return acceptable, flags


def transmission_layer(radiometry, frame):
    correction, flags = _direct_throughput(radiometry, frame)
    return Layer.build("neutral", "Direct neutral transmission", "fraction", "sequential",
                       correction, flags, (0, 1))


def angular_pair_throughput(radiometry, first, second):
    a, af = radiometry.normalized(first)
    b, bf = radiometry.normalized(second)
    return a+b, af | bf


def closure_layer(radiometry, clear_frame, first, second):
    direct, valid = _direct_throughput(radiometry, clear_frame)
    pair_total, pair_flags = angular_pair_throughput(radiometry, first, second)
    return Layer.build("closure", "Opposed cutoffs − direct transmission", "fraction", "diverging",
                       pair_total-direct, valid | pair_flags, (-.09, .09))
