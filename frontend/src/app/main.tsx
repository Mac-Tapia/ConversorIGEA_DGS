import { StrictMode } from 'react';
import { createRoot } from 'react-dom/client';
import App from './App';
import { SinPantallaEnBlanco } from '../shared/SinPantallaEnBlanco';
import { ConfirmProvider, ToastProvider } from '../shared/ui';
// 111:RF-35: los estilos base de React Flow, empaquetados por Vite desde el paquete local (086:RF-21: nada se pide de
// fuera); van antes de los propios, que mandan sobre ellos.
import '../../node_modules/@xyflow/react/dist/style.css';
import '../shared/styles.css';

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <ToastProvider>
      <ConfirmProvider>
        <SinPantallaEnBlanco><App /></SinPantallaEnBlanco>
      </ConfirmProvider>
    </ToastProvider>
  </StrictMode>,
);
