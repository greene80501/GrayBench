"""Bounded Matplotlib artist data for the protected figure conditions."""

import sys
from itertools import product

from graybench.circuit_wire import WireError, WireLimitError, fields, number
from graybench.graph_projection import ProjectionCodec
from graybench.graph_symbolic import name_value

MAX_AXES = 8
MAX_ARTISTS = 128
VIEW_TOLERANCE = 1e-9
AXIS_FIELDS = {
    "visible",
    "kind",
    "titles",
    "xticks",
    "yticks",
    "legend",
    "bars",
    "boxes",
    "text",
    "lines",
    "other",
}


def sequence(value, maximum=MAX_ARTISTS):
    if type(value) is not list or len(value) > maximum:
        raise WireLimitError("Invalid or excessive plot projection rows")
    return value


def point_in_view(x, axis_range):
    start, stop = sorted(axis_range)
    return start - VIEW_TOLERANCE <= x <= stop + VIEW_TOLERANCE


def shown(artist):
    alpha = artist.get_alpha()
    return bool(artist.get_visible() and (alpha is None or alpha > 0))


def drawn_color(color, background):
    from matplotlib.colors import to_rgba

    rgba = to_rgba(color)
    return rgba[3] > 0 and (background is None or rgba[:3] != background[:3])


def drawn_text(text, background):
    return shown(text) and text.get_fontsize() > 0 and drawn_color(text.get_color(), background)


def figure_background(figure):
    color = figure.get_facecolor()
    return color if figure.patch.get_visible() and color[3] == 1 else None


def axis_background(axis):
    base = figure_background(axis.figure)
    if not axis.axison or not axis.patch.get_visible():
        return base
    layer = axis.get_facecolor()
    opacity = layer[3]
    if opacity == 1:
        return layer
    if base is None:
        return None
    colors = zip(layer[:3], base[:3], strict=True)
    return tuple((1 - opacity) * b + opacity * a for a, b in colors) + (1.0,)


def within_figure(artist, renderer, pixels):
    width, height = pixels
    area = artist.get_window_extent(renderer)
    return 0 <= area.x0 < area.x1 <= width and 0 <= area.y0 < area.y1 <= height


def patch_swatch(patch):
    from matplotlib.colors import to_hex

    face = to_hex(patch.get_facecolor(), keep_alpha=True)
    edge = to_hex(patch.get_edgecolor(), keep_alpha=True)
    return f"{face},{edge},{patch.get_hatch() or ''}"


def legend_rows(axis, legends, renderer, figure_pixels):
    from matplotlib.patches import Patch

    active = [legend for legend in legends if legend is not None and shown(legend)]
    if not active:
        return []
    rows = []
    for legend in active:
        if not within_figure(legend, renderer, figure_pixels):
            continue
        labels, handles = legend.get_texts(), legend.legend_handles
        if len(labels) > MAX_ARTISTS or len(labels) != len(handles):
            raise WireError("Unsupported legend series")
        background = figure_background(axis.figure)
        for label, handle in zip(labels, handles, strict=True):
            if isinstance(handle, Patch) and shown(handle) and drawn_text(label, background):
                rows.append([label.get_text(), patch_swatch(handle)])
    return rows


def in_data_coordinates(artist, axis, transform):
    import numpy as np

    if transform != axis.transData or not shown(artist):
        return False
    if not artist.get_clip_on():
        return True
    if artist.get_clip_path() is not None:
        return False
    box = artist.get_clip_box()
    return box is None or bool(np.allclose(box.bounds, axis.bbox.bounds, atol=1e-8, rtol=0))


def axis_ticks(axis):
    labels = axis.get_ticklabels()
    if len(labels) > MAX_ARTISTS:
        raise WireLimitError("Too many plot tick labels")
    positions = {
        id(label): float(tick.get_loc())
        for tick in axis.get_major_ticks()
        for label in (tick.label1, tick.label2)
    }
    rows = dict.fromkeys(
        (label.get_text(), positions[id(label)])
        for label in labels
        if (
            drawn_text(label, figure_background(axis.axes.figure))
            and point_in_view(positions[id(label)], axis.get_view_interval())
        )
    )
    return [list(row) for row in rows]


def cuboid(points):
    coords = [set(points[:, index]) for index in range(3)]
    if not (
        len(coords[0]) == 2
        and len(coords[1]) == 2
        and len(coords[2]) in (1, 2)
        and set(map(tuple, points)) == set(product(*coords))
    ):
        raise WireError("Unsupported nonrectangular 3D bar")
    if len(coords[2]) == 2:
        faces = {frozenset(map(tuple, face)) for face in points.reshape(6, 4, 3)}
        required = {
            frozenset(p for p in product(*coords) if p[index] == side)
            for index, sides in enumerate(coords)
            for side in sides
        }
        if faces != required:
            raise WireError("Invalid 3D bar faces")
    return [float(bound) for values in coords for bound in (min(values), max(values))]


def boxes_3d(axis):
    import numpy as np
    from mpl_toolkits.mplot3d.art3d import Poly3DCollection

    result = []
    other = False
    for artist in axis.collections:
        if type(artist) is not Poly3DCollection:
            other = True
            continue
        vector = np.asarray(artist._vec)
        if vector.ndim != 2 or vector.shape[0] != 4 or vector.shape[1] > 24 * MAX_ARTISTS:
            raise WireLimitError("Unsupported 3D bar geometry")
        if not np.isfinite(vector).all():
            raise WireError("Nonfinite 3D bar geometry")
        if vector.shape[1] == 4 and np.all(vector[2] == 0):
            other |= shown(artist) and bool(np.any(np.asarray(artist._facecolor3d)[..., 3] >= 1))
            continue  # Qiskit's optional zero plane.
        if not vector.shape[1] or vector.shape[1] % 24 != 0:
            raise WireError("Expected six quadrilateral faces per 3D bar")
        count = vector.shape[1] // 24
        if len(result) + count > MAX_ARTISTS:
            raise WireLimitError("Too many 3D bars")
        segments = artist._segslices
        if [(s.start, s.stop, s.step) for s in segments] != [
            (start, start + 4, None) for start in range(0, 24 * count, 4)
        ]:
            raise WireError("Unsupported 3D face geometry")
        painted = np.resize(np.asarray(artist._facecolor3d).reshape(-1, 4)[:, 3], 6 * count) > 0
        outline = np.resize(np.asarray(artist._edgecolor3d).reshape(-1, 4)[:, 3], 6 * count) > 0
        painted |= outline & (np.resize(artist.get_linewidths(), 6 * count) > 0)
        visible = in_data_coordinates(artist, axis, artist.get_transform())
        for vertices, mask in zip(
            vector[:3].T.reshape(count, 24, 3), painted.reshape(count, 6), strict=True
        ):
            numeric = cuboid(vertices)
            limits = (axis.get_xlim(), axis.get_ylim(), axis.get_zlim())
            inside = all(point_in_view(v, limits[j // 2]) for j, v in enumerate(numeric))
            rendered = vertices.reshape(6, 4, 3)[mask, :, 2]
            full_height = (
                rendered.size and rendered.min() == numeric[-2] and rendered.max() == numeric[-1]
            )
            result.append([*numeric, bool(visible and inside and full_height)])
    return result, other


def capture_axis(axis, figure_legends, renderer, figure_pixels):
    from matplotlib.container import BarContainer
    from matplotlib.patches import Rectangle

    if any(
        len(items) > MAX_ARTISTS
        for items in (axis.containers, axis.patches, axis.collections, axis.lines, axis.texts)
    ):
        raise WireLimitError("Too many Matplotlib artists")
    xlim, ylim = axis.get_xlim(), axis.get_ylim()
    background = axis_background(axis)

    def inside(x, y):
        return point_in_view(x, xlim) and point_in_view(y, ylim)

    bars, patches = [], set()
    other = bool(axis.images or axis.artists)
    for container in axis.containers:
        if type(container) is not BarContainer:
            other = True
            continue
        if len(patches) + len(container.patches) > MAX_ARTISTS:
            raise WireLimitError("Too many histogram bars")
        rows = []
        for patch in container.patches:
            if type(patch) is not Rectangle:
                raise WireError("Unsupported bar patch type")
            patches.add(patch)
            x, y, w, h = map(
                float, (patch.get_x(), patch.get_y(), patch.get_width(), patch.get_height())
            )
            visible = (
                in_data_coordinates(patch, axis, patch.get_data_transform())
                and patch.get_angle() == 0
                and (
                    drawn_color(patch.get_facecolor(), background)
                    or (
                        patch.get_linewidth() > 0 and drawn_color(patch.get_edgecolor(), background)
                    )
                    or (patch.get_hatch() and drawn_color(patch._hatch_color, background))
                )
                and inside(x, y)
                and inside(x + w, y + h)
            )
            rows.append([patch_swatch(patch), x, y, w, h, bool(visible)])
        bars.append(
            {"label": container.get_label(), "orientation": container.orientation, "rows": rows}
        )
    other |= any(patch not in patches for patch in axis.patches)
    is_3d = axis.name == "3d"
    boxes, unknown = boxes_3d(axis) if is_3d else ([], bool(axis.collections))
    other |= unknown or (not is_3d and axis.name != "rectilinear")
    lines = []
    for line in axis.lines:
        x, y = line.get_xdata(orig=False), line.get_ydata(orig=False)
        if len(x) != len(y) or not 1 <= len(x) <= 16:
            raise WireLimitError("Unsupported device line geometry")
        points = [[float(a), float(b)] for a, b in zip(x, y, strict=True)]
        visible = (
            in_data_coordinates(line, axis, line.get_transform())
            and all(inside(a, b) for a, b in points)
            and line.get_linewidth() > 0
            and line.get_linestyle() not in ("None", " ", "")
            and len(line.get_path().vertices) == len(points)
            and drawn_color(line.get_color(), background)
        )
        lines.append({"points": points, "visible": bool(visible)})
    text = []
    for label in axis.texts:
        x, y = map(float, label.get_position())
        if (
            in_data_coordinates(label, axis, label.get_transform())
            and inside(x, y)
            and drawn_text(label, background)
        ):
            text.append([label.get_text(), x, y])
    legend_labels = legend_rows(axis, (axis.get_legend(), *figure_legends), renderer, figure_pixels)
    extent = axis.get_position()
    ticks_visible = axis._axis3don if is_3d else axis.axison
    visible = shown(axis) and (
        0 <= extent.x0 < extent.x1 <= 1
        and 0 <= extent.y0 < extent.y1 <= 1
        and axis.get_xscale() == axis.get_yscale() == "linear"
    )
    return {
        "visible": bool(visible),
        "kind": "3d" if is_3d else "2d",
        "titles": [
            title.get_text()
            for title in (axis.title, axis._left_title, axis._right_title)
            if (
                title.get_text()
                and drawn_text(title, figure_background(axis.figure))
                and within_figure(title, renderer, figure_pixels)
            )
        ],
        "xticks": axis_ticks(axis.xaxis) if ticks_visible and axis.xaxis.get_visible() else [],
        "yticks": axis_ticks(axis.yaxis) if ticks_visible and axis.yaxis.get_visible() else [],
        "legend": legend_labels,
        "bars": bars,
        "boxes": boxes,
        "text": text,
        "lines": lines,
        "other": bool(other),
    }


def validate_components(rows, names, numeric, boolean=0):
    for row in sequence(rows):
        if type(row) is not list or len(row) != names + numeric + boolean:
            raise WireError("Invalid plotted component")
        for value in row[:names]:
            name_value(value)
        for value in row[names : names + numeric]:
            number(value)
        if any(type(value) is not bool for value in row[names + numeric :]):
            raise WireError("Invalid plot visibility flag")


class FigureCodec(ProjectionCodec):
    kind = "figure_projection"

    def matches_native(self, value):
        module = sys.modules.get("matplotlib.figure")
        return module is not None and type(value) is getattr(module, "Figure", None)

    def capture(self, value):
        from matplotlib.backends.backend_agg import RendererAgg

        if len(value.axes) > MAX_AXES or len(value.legends) > MAX_AXES:
            raise WireLimitError("Too many figure axes")
        width, height = value.bbox.size
        if not (1 <= width <= 4096 and 1 <= height <= 4096 and width * height <= 4_194_304):
            raise WireLimitError("Figure exceeds the supported pixel area")
        pixels = (width, height)
        renderer = RendererAgg(int(width), int(height), value.dpi)
        title = value._suptitle
        if title is not None and not (
            drawn_text(title, figure_background(value)) and within_figure(title, renderer, pixels)
        ):
            title = None
        legends = value.legends if len(value.axes) == 1 else ()
        return {
            "visible": shown(value),
            "title": "" if title is None else title.get_text(),
            "axes": [capture_axis(axis, legends, renderer, pixels) for axis in value.axes],
        }

    def validate(self, state, index):
        fields(state, {"visible", "title", "axes"})
        if type(state["visible"]) is not bool:
            raise WireError("Invalid figure visibility")
        name_value(state["title"])
        for axis in sequence(state["axes"], MAX_AXES):
            fields(axis, AXIS_FIELDS)
            if (
                type(axis["visible"]) is not bool
                or type(axis["other"]) is not bool
                or axis["kind"] not in ("2d", "3d")
            ):
                raise WireError("Invalid projected axis")
            for title in sequence(axis["titles"], 3):
                name_value(title)
            validate_components(axis["legend"], 2, 0)
            for key in ("xticks", "yticks"):
                validate_components(axis[key], 1, 1)
            validate_components(axis["text"], 1, 2)
            validate_components(axis["boxes"], 0, 6, 1)
            count = 0
            for group in sequence(axis["bars"]):
                fields(group, {"label", "orientation", "rows"})
                name_value(group["label"])
                if group["orientation"] not in ("vertical", "horizontal"):
                    raise WireError("Unsupported bar orientation")
                validate_components(group["rows"], 1, 4, 1)
                count += len(group["rows"])
                if count > MAX_ARTISTS:
                    raise WireLimitError("Too many projected bars")
            for line in sequence(axis["lines"]):
                fields(line, {"points", "visible"})
                points = sequence(line["points"], 16)
                validate_components(points, 0, 2)
                if not points or type(line["visible"]) is not bool:
                    raise WireError("Invalid projected line")
