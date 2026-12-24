import { BaseEdge, useInternalNode, useStore } from '@xyflow/react';
import { LOW_ZOOM } from '../../canvas/layout';
import { roundedPath, routeLine } from './dfdLayout';

/** A line of the DFD: the route of dfdLayout, following its boxes as they are dragged, with its label in a pill of as
 * many lines as the text needs. The label is part of the line, so a click on either removes the flow (D-65). */
export function DfdEdge({ id, source, target, data, style, markerEnd, interactionWidth, labelStyle, labelBgStyle }) {
  const a = useInternalNode(source);
  const b = useInternalNode(target);
  const low = useStore((s) => s.transform[2] < LOW_ZOOM);
  const dots = useStore((s) => s.nodesConnectable);
  if (!a || !b) return null;
  const { points, label } = routeLine(a, b, data, dots ? 7 : 0);
  return (
    <>
      <BaseEdge id={id} path={roundedPath(points)} style={style} markerEnd={markerEnd} interactionWidth={interactionWidth} />
      {label && !low && (
        <g transform={`translate(${label.x - label.w / 2} ${label.y - label.h / 2})`}>
          <rect width={label.w} height={label.h} rx={11} style={labelBgStyle} />
          {label.lines.map((l, i) => (
            <text key={i} x={label.w / 2} y={15 + i * 14} textAnchor="middle" style={labelStyle}>{l}</text>))}
        </g>)}
    </>
  );
}
