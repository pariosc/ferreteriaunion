import { Injectable, signal } from '@angular/core';
import { BehaviorSubject } from 'rxjs';
import { Sucursal } from './sucursales.service';

export interface SucursalActiva {
  id: string;
  nombre: string;
}

@Injectable({ providedIn: 'root' })
export class SucursalContextService {
  private readonly storageId = 'sucursal_id';
  private readonly storageNombre = 'sucursal_nombre';
  private readonly subject = new BehaviorSubject<SucursalActiva | null>(this.readFromStorage());

  sucursal$ = this.subject.asObservable();
  sucursal = signal<SucursalActiva | null>(this.subject.value);

  constructor() {
    this.subject.subscribe(value => this.sucursal.set(value));
  }

  get id(): string {
    return this.subject.value?.id || sessionStorage.getItem(this.storageId) || '';
  }

  get nombre(): string {
    return this.subject.value?.nombre || sessionStorage.getItem(this.storageNombre) || '';
  }

  setSucursal(sucursal: SucursalActiva | Sucursal | null): void {
    if (!sucursal?.id) {
      this.clear();
      return;
    }
    const value = { id: sucursal.id, nombre: sucursal.nombre || 'Sucursal' };
    sessionStorage.setItem(this.storageId, value.id);
    sessionStorage.setItem(this.storageNombre, value.nombre);
    this.subject.next(value);
  }

  syncAssignedSucursal(sucursal: SucursalActiva | null): void {
    const currentId = this.subject.value?.id || '';
    const nextId = sucursal?.id || '';
    if (!nextId) {
      this.clear();
      return;
    }
    const value = { id: nextId, nombre: sucursal?.nombre || 'Sucursal' };
    sessionStorage.setItem(this.storageId, value.id);
    sessionStorage.setItem(this.storageNombre, value.nombre);
    if (currentId !== value.id || this.subject.value?.nombre !== value.nombre) {
      this.subject.next(value);
    }
  }

  ensureSucursal(sucursales: Sucursal[]): SucursalActiva | null {
    const activas = (sucursales || []).filter(s => s.esta_activo !== false);
    if (this.id) {
      const found = activas.find(s => s.id === this.id) || sucursales.find(s => s.id === this.id);
      if (found) {
        this.setSucursal(found);
        return { id: found.id, nombre: found.nombre };
      }
    }
    const first = activas[0] || sucursales[0];
    if (first) {
      this.setSucursal(first);
      return { id: first.id, nombre: first.nombre };
    }
    this.clear();
    return null;
  }

  clear(): void {
    sessionStorage.removeItem(this.storageId);
    sessionStorage.removeItem(this.storageNombre);
    this.subject.next(null);
  }

  private readFromStorage(): SucursalActiva | null {
    const id = sessionStorage.getItem(this.storageId) || '';
    if (!id) return null;
    return { id, nombre: sessionStorage.getItem(this.storageNombre) || 'Sucursal' };
  }
}
