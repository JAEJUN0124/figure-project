import { StrictMode } from 'react';
import { createRoot } from 'react-dom/client';
import { ListPage } from './views/list/ListPage';
import '@fontsource-variable/noto-sans-kr/index.css';
import './styles/tokens.css';
import './styles/base.css';
import './styles/list.css';

const root = document.getElementById('root');
if (root === null) {
  throw new Error('root 요소가 없습니다.');
}

createRoot(root).render(
  <StrictMode>
    <ListPage />
  </StrictMode>,
);
