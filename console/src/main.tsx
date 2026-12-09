import '@databricks/design-system/index.css';
import '@databricks/design-system/fonts/dm-sans.css';
import './app.css';

import { ApplyGlobalStyles, DesignSystemProvider } from '@databricks/design-system';
import { StrictMode } from 'react';
import { createRoot } from 'react-dom/client';

import { App } from './App';

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <DesignSystemProvider>
      <ApplyGlobalStyles />
      <App />
    </DesignSystemProvider>
  </StrictMode>,
);
