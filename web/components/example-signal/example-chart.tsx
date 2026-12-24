"use client";

import { useEffect, useRef, useState } from "react";

import type { Candle } from "@/components/example-signal/candles";
import {
  type ChartLayout,
  drawChart,
  type Point,
} from "@/components/example-signal/draw-chart";
import { momentAt } from "@/components/example-signal/timeline";

/** The `wide` breakpoint in `globals.css`. */
const WIDE_SCREEN = "(min-width: 68.75rem)";
const SHARPEST_PIXEL_RATIO = 2;

type ExampleChartProps = {
  clock: number;
  candlesAfterEntry: readonly Candle[];
  place: "landing" | "form";
};

/** The example trade on a canvas, filling its parent. Next to a form, it follows the mouse with a crosshair. */
export function ExampleChart({
  clock,
  candlesAfterEntry,
  place,
}: ExampleChartProps) {
  const canvasRef = useRef<HTMLCanvasElement>(null);
  const [size, setSize] = useState({ width: 0, height: 0 });
  const [pointer, setPointer] = useState<Point | null>(null);

  useEffect(() => {
    function measure() {
      if (canvasRef.current) {
        const { clientWidth, clientHeight } = canvasRef.current;
        setSize({ width: clientWidth, height: clientHeight });
      }
    }

    const observer = new ResizeObserver(measure);
    if (canvasRef.current) {
      observer.observe(canvasRef.current);
    }
    // A canvas doesn't redraw itself once the font has loaded.
    document.fonts.ready.then(measure);
    return () => observer.disconnect();
  }, []);

  useEffect(() => {
    const canvas = canvasRef.current;
    const pen = canvas?.getContext("2d");
    if (!canvas || !pen || size.width === 0) {
      return;
    }

    const pixelRatio = Math.min(SHARPEST_PIXEL_RATIO, window.devicePixelRatio);
    canvas.width = size.width * pixelRatio;
    canvas.height = size.height * pixelRatio;
    const styles = getComputedStyle(canvas);
    drawChart(pen, {
      moment: momentAt(clock, candlesAfterEntry),
      candlesAfterCount: candlesAfterEntry.length,
      layout: layoutFor(place),
      ...size,
      pixelRatio,
      pointer,
      color: (name) => styles.getPropertyValue(`--color-${name}`),
      fontFamily: styles.fontFamily,
    });
  }, [clock, candlesAfterEntry, place, size, pointer]);

  return (
    <canvas
      ref={canvasRef}
      className={`absolute inset-0 size-full ${place === "form" ? "wide:cursor-crosshair" : ""}`}
      onPointerMove={({ nativeEvent }) => {
        if (
          layoutFor(place) === "beside-form" &&
          nativeEvent.pointerType === "mouse"
        ) {
          setPointer({ x: nativeEvent.offsetX, y: nativeEvent.offsetY });
        }
      }}
      onPointerLeave={() => setPointer(null)}
    />
  );
}

function layoutFor(place: ExampleChartProps["place"]): ChartLayout {
  if (place === "landing") {
    return "landing";
  }
  return window.matchMedia(WIDE_SCREEN).matches ? "beside-form" : "behind-form";
}
