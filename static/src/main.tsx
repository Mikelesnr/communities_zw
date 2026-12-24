import { createInertiaApp } from '@inertiajs/react';
import { createRoot } from 'react-dom/client';
import './app.css';

const el = document.getElementById('app');

if (el) {
  createInertiaApp({
    resolve: (name) => {
      const pages = import.meta.glob('./Pages/**/*.tsx', { eager: true }) as Record<
        string,
        { default: React.ComponentType<any> }
      >;
      const page = pages[`./Pages/${name}.tsx`];
      if (!page) {
        throw new Error(`Inertia page not found: ./Pages/${name}.tsx`);
      }
      return page;
    },
    setup({ App, props }) {
      createRoot(el).render(<App {...props} />);
    },
  });
}
