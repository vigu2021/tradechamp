"use client";

import { useEffect, useRef, useState } from "react";

import {
  type ChartLayout,
  drawChart,
  type Point,
} from "@/components/example-signal/draw-chart";
import type { Moment } from "@/components/example-signal/timeline";

/** The `wide` breakpoint in `globals.css`. */
const WIDE_SCREEN = "(min-width: 68.75rem)";
const SHARPEST_PIXEL_RATIO = 2;

type ExampleChartProps = {
  moment: Moment;
  /** How many candles there will be after the entry once it has finished. */
  candlesAfterCount: number;
  place: "landing" | "form";
};

/** The example trade on a canvas, filling its parent. Next to a form, it follows the mouse with a crosshair. */
export function ExampleChart({
  moment,
  candlesAfterCount,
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
    resize(canvas, size.width * pixelRatio, size.height * pixelRatio);
    const layout = layoutFor(place);
    const styles = getComputedStyle(canvas);
    drawChart(pen, {
      moment,
      candlesAfterCount,
      layout,
      ...size,
      pixelRatio,
      // The window may have shrunk since the mouse was here.
      pointer: layout === "beside-form" ? pointer : null,
      color: (name) => styles.getPropertyValue(`--color-${name}`),
      fontFamily: styles.fontFamily,
    });
  }, [moment, candlesAfterCount, place, size, pointer]);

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

/** Only when needed: setting a canvas's size empties it and makes the browser build it again. */
function resize(canvas: HTMLCanvasElement, width: number, height: number) {
  if (canvas.width !== Math.floor(width)) {
    canvas.width = width;
  }
  if (canvas.height !== Math.floor(height)) {
    canvas.height = height;
  }
}

function layoutFor(place: ExampleChartProps["place"]): ChartLayout {
  if (place === "landing") {
    return "landing";
  }
  return window.matchMedia(WIDE_SCREEN).matches ? "beside-form" : "behind-form";
}
