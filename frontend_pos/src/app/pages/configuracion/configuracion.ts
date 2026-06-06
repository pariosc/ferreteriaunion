import { Component, OnInit } from '@angular/core';
import { CommonModule } from '@angular/common';
import { RouterModule } from '@angular/router';
import { MatIconModule } from '@angular/material/icon';

@Component({
  selector: 'app-configuracion',
  standalone: true,
  imports: [CommonModule, RouterModule, MatIconModule],
  templateUrl: './configuracion.html',
  styleUrls: ['./configuracion.scss']
})
export class Configuracion {}