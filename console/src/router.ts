import { useEffect, useState } from 'react';

// Hash routes (#/agents/<id>), so the server serves one page for every screen.
export interface Route {
  parts: string[];
  params: URLSearchParams;
}

function read(): Route {
  const [path, query] = (location.hash.slice(1) || '/agents').split('?');
  return { parts: path.split('/').filter(Boolean).map(decodeURIComponent), params: new URLSearchParams(query || '') };
}

export function useRoute(): Route {
  const [route, setRoute] = useState(read);
  useEffect(() => {
    const on = () => setRoute(read());
    window.addEventListener('hashchange', on);
    return () => window.removeEventListener('hashchange', on);
  }, []);
  return route;
}

export const go = (hash: string) => {
  location.hash = hash;
};
