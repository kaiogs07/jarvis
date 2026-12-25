// Modelos prontos do holograma: abrem na hora, sem agente. O código mora em prontos.js, no mesmo
// formato dos modelos gerados, para o agente poder refinar uma cópia sem refazer do zero.
import * as THREE from "three";
import { ajudantes, PRONTOS } from "./prontos.js";

export type Modelo = { objeto: THREE.Object3D; atualizar?: (t: number) => void };

export function modeloPronto(chave: string): Modelo {
  return (PRONTOS[chave] || PRONTOS.nucleo)(THREE, ajudantes(THREE));
}
