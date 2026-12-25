import type * as THREE from "three";

export type Ajudantes = Record<string, (...args: never[]) => unknown>;
export type CriarPronto = (three: typeof THREE, ajudantes: Ajudantes) => { objeto: THREE.Object3D; atualizar?: (t: number) => void };

export function ajudantes(three: typeof THREE): Ajudantes;
export const PRONTOS: Record<string, CriarPronto>;
