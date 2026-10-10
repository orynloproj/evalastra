import { Area, AreaChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";

export function AccuracyChart({ points }: { points: Array<{ name: string; accuracy: number | null }> }) {
  const data = points.map((point) => ({
    name: point.name,
    accuracy: point.accuracy === null ? null : Math.round(point.accuracy * 1000) / 10,
  }));
  return (
    <div className="h-64 w-full">
      <ResponsiveContainer>
        <AreaChart data={data}>
          <XAxis dataKey="name" tick={{ fontSize: 12 }} />
          <YAxis domain={[0, 100]} tick={{ fontSize: 12 }} />
          <Tooltip />
          <Area type="monotone" dataKey="accuracy" stroke="#2563EB" fill="#DBEAFE" />
        </AreaChart>
      </ResponsiveContainer>
    </div>
  );
}
