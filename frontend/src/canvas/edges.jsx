import { BezierEdge, SmoothStepEdge, useStore } from '@xyflow/react';
import { LOW_ZOOM } from './layout';

export function LabelledEdge(props) {
  const low = useStore((s) => s.transform[2] < LOW_ZOOM);
  return <SmoothStepEdge {...props} label={low ? undefined : props.label} />;
}

export function CurvedEdge(props) {
  const low = useStore((s) => s.transform[2] < LOW_ZOOM);
  return <BezierEdge {...props} label={low ? undefined : props.label} />;
}

export const EDGE_TYPES = { labelled: LabelledEdge, curved: CurvedEdge };

export function edgeLook(palette, hot = false) {
  const stroke = hot ? palette.brand.ftcViolet : palette.brand.muted;
  return {
    style: { stroke, strokeWidth: hot ? 2 : 1.5 },
    markerColor: stroke,
    labelStyle: { fill: hot ? palette.brand.purpleText : palette.text.secondary, fontSize: 11.5, fontWeight: 500 },
    labelBgStyle: { fill: palette.background.paper, stroke: palette.brand.lineStrong, strokeWidth: 1 },
    labelBgPadding: [8, 4],
    labelBgBorderRadius: 11,
  };
}
