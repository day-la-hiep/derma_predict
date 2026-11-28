"use client";

import { useMemo, useState, useRef, useEffect, useCallback } from "react";
import { ZoomIn, ZoomOut, RotateCcw, Maximize2, CircleDot } from "lucide-react";
import { cn } from "@/lib/utils";
import { Button } from "@/components/ui/button";
import { Hint } from "@/components/ui/hint";
import {
  JOURNEY_NODE_CONFIG,
  JOURNEY_EDGE_CONFIG,
  DEFAULT_JOURNEY_NODE_CONFIG,
} from "../constants";
import type {
  PatientJourneyGraph,
  PatientJourneyNode,
} from "../types";

interface PatientJourneyCanvasProps {
  graph: PatientJourneyGraph;
  selectedNodeId: string | null;
  onSelectNode: (node: PatientJourneyNode | null) => void;
  activeFilter: string | null;
}

export function PatientJourneyCanvas({
  graph,
  selectedNodeId,
  onSelectNode,
  activeFilter,
}: PatientJourneyCanvasProps) {
  const containerRef = useRef<HTMLDivElement>(null);
  const [zoom, setZoom] = useState(1);
  const [pan, setPan] = useState({ x: 40, y: 40 });
  const [isDragging, setIsDragging] = useState(false);
  const [dragStart, setDragStart] = useState({ x: 0, y: 0 });
  const [hoveredNodeId, setHoveredNodeId] = useState<string | null>(null);
  const movedRef = useRef(false);
  const pressRef = useRef({ x: 0, y: 0 });

  const { positionedNodes, nodeMap } = useMemo(() => {
    const columns = [
      graph.nodes.filter((node) => node.label === "Patient"),
      graph.nodes.filter((node) => node.label.startsWith("Pt")),
      graph.nodes.filter((node) => node.label.startsWith("graph")),
    ];
    const height = Math.max(260, ...columns.map((nodes) => (nodes.length - 1) * 100));
    const positionedNodes = columns.flatMap((nodes, column) => nodes.map((node, row) => ({
      ...node,
      x: 65 + column * 255,
      y: nodes.length === 1 ? height / 2 + 50 : 50 + row * height / (nodes.length - 1),
      radius: column === 0 ? 42 : 32,
    })));
    return { positionedNodes, nodeMap: new Map(positionedNodes.map((node) => [node.id, node])) };
  }, [graph]);

  // Các cạnh hợp lệ có cả source và target toạ độ
  const edgesWithCoords = useMemo(() => {
    return graph.edges
      .map((edge) => {
        const source = nodeMap.get(edge.source);
        const target = nodeMap.get(edge.target);
        if (!source || !target) return null;
        return { ...edge, sourceNode: source, targetNode: target };
      })
      .filter((e): e is NonNullable<typeof e> => Boolean(e));
  }, [graph.edges, nodeMap]);

  // Hover: làm nổi node + láng giềng + cạnh nối trực tiếp (hiện nhãn quan hệ). Click (selected): tập trung, ẩn gần hết phần còn lại.
  const focusId = selectedNodeId;
  const activeId = focusId ?? hoveredNodeId;
  const { activeEdges, activeNodes } = useMemo(() => {
    const edges = new Set<number>();
    const nodes = new Set<string>();
    if (!activeId) return { activeEdges: edges, activeNodes: nodes };
    nodes.add(activeId);
    edgesWithCoords.forEach((e, idx) => {
      if (e.source === activeId || e.target === activeId) {
        edges.add(idx);
        nodes.add(e.source);
        nodes.add(e.target);
      }
    });
    return { activeEdges: edges, activeNodes: nodes };
  }, [activeId, edgesWithCoords]);
  const fadedOpacity = focusId ? "opacity-[0.08]" : "opacity-25";

  // Xử lý kéo thả canvas
  const handleMouseDown = (e: React.MouseEvent) => {
    if ((e.target as HTMLElement).closest(".node-element")) return;
    movedRef.current = false;
    pressRef.current = { x: e.clientX, y: e.clientY };
    setIsDragging(true);
    setDragStart({ x: e.clientX - pan.x, y: e.clientY - pan.y });
  };

  const handleMouseMove = useCallback((e: MouseEvent) => {
    if (!isDragging) return;
    if (Math.abs(e.clientX - pressRef.current.x) + Math.abs(e.clientY - pressRef.current.y) > 3) movedRef.current = true;
    setPan({
      x: e.clientX - dragStart.x,
      y: e.clientY - dragStart.y,
    });
  }, [isDragging, dragStart]);

  const handleMouseUp = useCallback(() => {
    setIsDragging(false);
  }, []);

  useEffect(() => {
    if (isDragging) {
      window.addEventListener("mousemove", handleMouseMove);
      window.addEventListener("mouseup", handleMouseUp);
      return () => {
        window.removeEventListener("mousemove", handleMouseMove);
        window.removeEventListener("mouseup", handleMouseUp);
      };
    }
  }, [isDragging, handleMouseMove, handleMouseUp]);

  useEffect(() => {
    const container = containerRef.current;
    if (!container) return;

    const handleWheel = (event: WheelEvent) => {
      event.preventDefault();
      if (event.deltaY === 0) return;
      const zoomFactor = event.deltaY < 0 ? 1.1 : 0.9;
      setZoom((prev) => Math.min(Math.max(prev * zoomFactor, 0.35), 2.5));
    };

    // React dùng listener passive cho wheel, nên cần đăng ký trực tiếp để chặn cuộn trang.
    container.addEventListener("wheel", handleWheel, { passive: false });
    return () => container.removeEventListener("wheel", handleWheel);
  }, []);

  // Tự động căn chỉnh toàn bộ các node vào vừa vặn giữa khung nhìn
  const fitView = useCallback(() => {
    if (!containerRef.current || positionedNodes.length === 0) return;
    const { clientWidth: width, clientHeight: height } = containerRef.current;
    if (width === 0 || height === 0) return;

    let minX = Infinity;
    let maxX = -Infinity;
    let minY = Infinity;
    let maxY = -Infinity;

    positionedNodes.forEach((n) => {
      minX = Math.min(minX, n.x - n.radius - 30);
      maxX = Math.max(maxX, n.x + n.radius + 30);
      minY = Math.min(minY, n.y - n.radius - 30);
      maxY = Math.max(maxY, n.y + n.radius + 40);
    });

    const graphWidth = maxX - minX;
    const graphHeight = maxY - minY;

    const padding = 40;
    const availableWidth = Math.max(width - padding * 2, 100);
    const availableHeight = Math.max(height - padding * 2, 100);

    const scaleX = availableWidth / graphWidth;
    const scaleY = availableHeight / graphHeight;
    const newZoom = Math.min(Math.max(Math.min(scaleX, scaleY), 0.35), 1.1);

    const centerX = (minX + maxX) / 2;
    const centerYPos = (minY + maxY) / 2;

    const newPanX = width / 2 - centerX * newZoom;
    const newPanY = height / 2 - centerYPos * newZoom;

    setZoom(Number(newZoom.toFixed(2)));
    setPan({ x: Math.round(newPanX), y: Math.round(newPanY) });
  }, [positionedNodes]);

  // Tự động căn chỉnh khi đồ thị được nạp lần đầu hoặc kích thước container thay đổi
  useEffect(() => {
    if (positionedNodes.length === 0 || !containerRef.current) return;
    const el = containerRef.current;

    // Chạy fitView ngay khi mount và sau đó 120ms (sau khi modal transition hoàn tất)
    fitView();
    const timer = setTimeout(() => {
      fitView();
    }, 120);

    const observer = new ResizeObserver(() => {
      fitView();
    });
    observer.observe(el);

    return () => {
      clearTimeout(timer);
      observer.disconnect();
    };
  }, [positionedNodes.length, fitView]);

  return (
    <div
      ref={containerRef}
      onMouseDown={handleMouseDown}
      // bấm vào nền (không phải kéo) thì bỏ tập trung
      onClick={(e) => {
        if (!(e.target as HTMLElement).closest(".node-element") && !movedRef.current && selectedNodeId) onSelectNode(null);
      }}
      className={cn(
        "relative h-full w-full overflow-hidden select-none bg-radial from-muted/20 to-background",
        isDragging ? "cursor-grabbing" : "cursor-grab"
      )}
    >
      {/* Background Dots Pattern */}
      <svg className="absolute inset-0 h-full w-full pointer-events-none opacity-20">
        <defs>
          <pattern id="graph-grid" width="24" height="24" patternUnits="userSpaceOnUse">
            <circle cx="2" cy="2" r="1" className="fill-foreground" />
          </pattern>
        </defs>
        <rect width="100%" height="100%" fill="url(#graph-grid)" />
      </svg>

      {/* Floating Controls Toolbar */}
      <div className="absolute bottom-4 left-4 z-10 flex items-center gap-1 rounded-xl border border-border bg-card/90 p-1 shadow-md backdrop-blur-md">
        <Hint side="top" content="Phóng to">
          <Button
            variant="ghost"
            size="icon-xs"
            onClick={() => setZoom((z) => Math.min(z + 0.15, 2.5))}
          >
            <ZoomIn className="size-4" />
          </Button>
        </Hint>
        <Hint side="top" content="Thu nhỏ">
          <Button
            variant="ghost"
            size="icon-xs"
            onClick={() => setZoom((z) => Math.max(z - 0.15, 0.35))}
          >
            <ZoomOut className="size-4" />
          </Button>
        </Hint>
        <div className="h-4 w-px bg-border my-auto mx-0.5" />
        <Hint side="top" content="Vừa khung nhìn (Fit view)">
          <Button variant="ghost" size="icon-xs" onClick={() => fitView()}>
            <Maximize2 className="size-4" />
          </Button>
        </Hint>
        <Hint side="top" content="Đặt lại 100%">
          <Button variant="ghost" size="icon-xs" onClick={() => { setZoom(1); fitView(); }}>
            <RotateCcw className="size-4" />
          </Button>
        </Hint>
        <Hint side="top" content={`Tỷ lệ: ${Math.round(zoom * 100)}%`}>
          <span className="px-1.5 text-[11px] font-mono text-muted-foreground">
            {Math.round(zoom * 100)}%
          </span>
        </Hint>
      </div>

      {/* SVG Canvas */}
      <svg className="h-full w-full overflow-hidden">
        <defs>
          {/* Mũi tên định hướng cho từng loại liên kết */}
          {Object.entries(JOURNEY_EDGE_CONFIG).map(([type, cfg]) => (
            <marker
              key={type}
              id={`arrow-${type}`}
              viewBox="0 0 10 10"
              refX="18"
              refY="5"
              markerWidth="6"
              markerHeight="6"
              orient="auto-start-reverse"
            >
              <path d="M 0 1.5 L 8 5 L 0 8.5 z" fill={cfg.strokeColor} />
            </marker>
          ))}
          <filter id="node-shadow" x="-20%" y="-20%" width="140%" height="140%">
            <feDropShadow dx="0" dy="2" stdDeviation="3" floodOpacity="0.15" />
          </filter>
        </defs>

        {/* Viewport Transform Group */}
        <g
          transform={`translate(${pan.x}, ${pan.y}) scale(${zoom})`}
          style={{
            transformOrigin: "0 0",
            transition: isDragging ? "none" : "transform 0.08s ease-out",
          }}
        >

        {/* 1. Render Edges */}
        <g className="edges-layer">
          {edgesWithCoords.map((edge, idx) => {
            const isHighlighted = activeEdges.has(idx);
            const isDimmed = Boolean(activeId) && !isHighlighted;
            const edgeCfg = JOURNEY_EDGE_CONFIG[edge.type] ?? {
              label: edge.type,
              strokeColor: "#94a3b8",
            };
            const { x: sx, y: sy } = edge.sourceNode;
            const { x: tx, y: ty, radius } = edge.targetNode;
            const distance = Math.hypot(tx - sx, ty - sy) || 1;
            const ex = tx - (tx - sx) * (radius + 5) / distance;
            const ey = ty - (ty - sy) * (radius + 5) / distance;
            // hai node cùng cột (vd EVOLVES_TO giữa hai biểu hiện): vẽ cung lệch trái để không đè lên các node ở giữa
            const sameColumn = sx === tx;
            const bend = sx - 70;
            const cx = sameColumn ? bend + 18 : (sx + tx) / 2;
            const cy = (sy + ty) / 2;
            const endY = ty - Math.sign(ty - sy) * (radius + 5);
            const pathData = sameColumn ? `M ${sx - radius} ${sy} Q ${bend} ${cy} ${tx - radius * 0.7} ${endY}` : `M ${sx} ${sy} L ${ex} ${ey}`;

            return (
              <g
                key={edge.id ?? `edge-${idx}`}
                className={cn("pointer-events-none transition-opacity duration-200", isDimmed && fadedOpacity)}
              >
                {/* Đường dẫn chính */}
                <path
                  d={pathData}
                  fill="none"
                  stroke={edgeCfg.strokeColor}
                  strokeWidth={isHighlighted ? 2.5 : 1.5}
                  strokeDasharray={edgeCfg.dashed || edge.properties.status === "superseded" || edge.properties.polarity === "absent" ? "5 4" : undefined}
                  markerEnd={`url(#arrow-${edge.type})`}
                />
                {/* Nhãn quan hệ chỉ hiện cho cạnh của node đang hover / tập trung, để đồ thị không rối */}
                {isHighlighted && (
                <text
                  x={cx}
                  y={cy - 6}
                  textAnchor="middle"
                  className={cn(
                    "text-[10px] font-semibold tracking-wide fill-foreground pointer-events-none select-none"
                  )}
                  style={{
                    backgroundColor: "var(--background)",
                    paintOrder: "stroke",
                    stroke: "var(--card)",
                    strokeWidth: 3,
                    strokeLinejoin: "round",
                  }}
                >
                  {edgeCfg.label}
                </text>
                )}
              </g>
            );
          })}
        </g>

        {/* 2. Render Nodes */}
        <g className="nodes-layer">
          {positionedNodes.map((node) => {
            const isSelected = selectedNodeId === node.id;
            const isHovered = hoveredNodeId === node.id;
            const isFaded = Boolean(activeId) && !activeNodes.has(node.id);
            const isFilteredOut = activeFilter !== "all" && node.label !== "Patient" &&
              node.label !== activeFilter && !graph.edges.some((edge) =>
                edge.type === activeFilter && (edge.source === node.id || edge.target === node.id),
              );
            const cfg = JOURNEY_NODE_CONFIG[node.label] ?? DEFAULT_JOURNEY_NODE_CONFIG;
            const Icon = cfg.icon ?? CircleDot;

            return (
              <g
                key={node.id}
                transform={`translate(${node.x}, ${node.y})`}
                onClick={(e) => {
                  e.stopPropagation();
                  onSelectNode(isSelected ? null : node);
                }}
                onMouseEnter={() => setHoveredNodeId(node.id)}
                onMouseLeave={() => setHoveredNodeId(null)}
                className={cn(
                  "node-element cursor-pointer transition-opacity duration-200",
                  isFilteredOut && "opacity-25 grayscale",
                  isFaded && fadedOpacity
                )}
              >
                {/* Quầng sáng khi hover (không dùng scale: CSS scale trên <g> SVG lấy gốc ở góc khung nên node bị lệch) */}
                {isHovered && !isSelected && <circle r={node.radius + 5} fill={cfg.dotColor} fillOpacity="0.12" stroke={cfg.dotColor} strokeOpacity="0.5" strokeWidth="1.5" />}
                {/* Vòng hào quang khi selected */}
                {isSelected && (
                  <circle
                    r={node.radius + 6}
                    fill="none"
                    stroke={cfg.dotColor}
                    strokeWidth="2.5"
                    strokeDasharray="4 2"
                    className="animate-spin"
                    style={{ transformOrigin: "0 0" }}
                  />
                )}

                {/* Vòng tròn thân Node */}
                <circle
                  r={node.radius}
                  fill="var(--card)"
                  stroke={cfg.dotColor}
                  strokeWidth={isSelected || isHovered ? 2.5 : 1.5}
                  filter="url(#node-shadow)"
                />

                {/* Chấm chỉ báo màu */}
                <circle
                  r={node.radius - 4}
                  fill={cfg.dotColor}
                  fillOpacity="0.12"
                />

                {/* Icon ở trung tâm */}
                <foreignObject
                  x={-12}
                  y={node.label === "Patient" ? -18 : -12}
                  width="24"
                  height="24"
                  className="pointer-events-none"
                >
                  <div className="flex h-full w-full items-center justify-center text-foreground">
                    {Icon ? <Icon className="size-4" style={{ color: cfg.dotColor }} /> : null}
                  </div>
                </foreignObject>

                {/* Label ngắn gọn phía dưới */}
                <text
                  x="0"
                  y={node.radius + 15}
                  textAnchor="middle"
                  className="text-[11px] font-semibold fill-foreground pointer-events-none select-none"
                  style={{ paintOrder: "stroke", stroke: "var(--background)", strokeWidth: 3, strokeLinejoin: "round" }}
                >
                  {isHovered || isSelected || node.name.length <= 18 ? node.name : `${node.name.slice(0, 16)}…`}
                </text>

                {/* Sub-label loại node */}
                <text
                  x="0"
                  y={node.radius + 27}
                  textAnchor="middle"
                  className="text-[9px] font-medium fill-muted-foreground pointer-events-none select-none"
                >
                  {cfg.label}
                </text>
              </g>
            );
          })}
        </g>
        </g>
      </svg>
    </div>
  );
}
