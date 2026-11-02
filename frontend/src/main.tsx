import { createRoot } from 'react-dom/client'
import { BrowserRouter } from 'react-router-dom'
import './index.css'
import App from './App.tsx'

// 2026-10-29 - без StrictMode: Univer владеет своим куском DOM сам (внутри
// у него собственный React-рендер для тулбара/ленты) и не переживает
// намеренный dev-only двойной mount/unmount StrictMode - ловили
// "Attempted to synchronously unmount a root while React was already
// rendering" / "removeChild... not a child of this node", грид оставался
// в сломанном состоянии (клики по ячейкам не доходили до обработчика).
// StrictMode's double-invoke - только для dev, на прод-сборку не влияет.
createRoot(document.getElementById('root')!).render(
  <BrowserRouter>
    <App />
  </BrowserRouter>,
)
