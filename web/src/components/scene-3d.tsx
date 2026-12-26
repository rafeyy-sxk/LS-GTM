"use client";

import { Canvas } from "@react-three/fiber";
import { Float, OrbitControls, Stars } from "@react-three/drei";
import { useMemo } from "react";

function Globe({ points }: { points: number }) {
  const nodes = useMemo(
    () =>
      Array.from({ length: Math.max(points, 8) }).map((_, index) => {
        const phi = Math.acos(-1 + (2 * index) / Math.max(points, 8));
        const theta = Math.sqrt(Math.max(points, 8) * Math.PI) * phi;
        return [Math.cos(theta) * Math.sin(phi) * 1.35, Math.sin(theta) * Math.sin(phi) * 1.35, Math.cos(phi) * 1.35] as const;
      }),
    [points],
  );

  return (
    <Float speed={1.2} rotationIntensity={0.4} floatIntensity={0.6}>
      <mesh>
        <sphereGeometry args={[1.2, 48, 48]} />
        <meshStandardMaterial color="#0f766e" roughness={0.35} metalness={0.2} transparent opacity={0.85} />
      </mesh>
      {nodes.map((position, index) => (
        <mesh key={index} position={position}>
          <sphereGeometry args={[0.045, 12, 12]} />
          <meshStandardMaterial color={index % 2 ? "#99f6e4" : "#fbbf24"} />
        </mesh>
      ))}
    </Float>
  );
}

export default function Scene3D({ points = 18 }: { points?: number }) {
  return (
    <div className="h-64 w-full overflow-hidden rounded-2xl bg-[#071018]">
      <Canvas camera={{ position: [0, 0, 4.2], fov: 45 }} dpr={[1, 1.5]}>
        <ambientLight intensity={0.6} />
        <pointLight position={[4, 4, 4]} intensity={1.2} />
        <Stars radius={40} depth={20} count={800} factor={2} fade />
        <Globe points={points} />
        <OrbitControls enablePan={false} autoRotate autoRotateSpeed={0.6} />
      </Canvas>
    </div>
  );
}
