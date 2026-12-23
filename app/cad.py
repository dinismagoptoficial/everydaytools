"""DXF and DWG to PDF. DWG uses the separate dwg2dxf program when it is installed."""
import shutil
import subprocess
from pathlib import Path

import ezdxf
from ezdxf.addons.drawing import Frontend, RenderContext
from ezdxf.addons.drawing.matplotlib import MatplotlibBackend
from ezdxf.addons.drawing.properties import LayoutProperties

from . import config


def dwg_to_dxf(source, dest):
    tool = shutil.which("dwg2dxf")
    if not tool:
        raise ValueError("tool_unavailable")
    result = subprocess.run(
        [tool, "-y", "-o", str(dest), str(source)],
        stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        timeout=min(120, config.JOB_TIMEOUT), check=False,
    )
    if result.returncode != 0 or not dest.is_file():
        raise ValueError("conversion_failed")


def cad_pdf(paths, output, options):
    source = Path(paths[0])
    work = output.parent
    if source.suffix.lower() == ".dwg":
        converted = work / "drawing.dxf"
        dwg_to_dxf(source, converted)
        source = converted
    try:
        doc = ezdxf.readfile(source)
    except Exception as exc:
        raise ValueError("damaged_file") from exc
    layout_name = str(options.get("layout", "")).strip()
    if layout_name:
        if layout_name not in doc.layouts:
            raise ValueError("invalid_option")
        layout = doc.layouts.get(layout_name)
    else:
        papers = [layout for layout in doc.layouts if layout.name != "Model"]
        layout = papers[0] if papers else doc.modelspace()
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    fig = plt.figure(figsize=(11.69, 8.27))
    ax = fig.add_axes([0.02, 0.02, 0.96, 0.96])
    ax.set_axis_off()
    context = RenderContext(doc)
    backend = MatplotlibBackend(ax)
    Frontend(context, backend).draw_layout(layout, finalize=True, layout_properties=LayoutProperties.from_layout(layout))
    target = output / "drawing.pdf"
    fig.savefig(target, format="pdf")
    plt.close(fig)
    if not target.is_file() or target.stat().st_size < 100:
        raise ValueError("conversion_failed")
