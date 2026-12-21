import { useEffect, useRef, useState } from 'react';
import Brand from './components/Brand.jsx';
import HealthBar from './components/HealthBar.jsx';
import Icon from './components/Icon.jsx';
import { useSlidingIndicator } from './components/Motion.jsx';
import { ToastProvider } from './components/Toast.jsx';
import AssessmentPage from './pages/Assessment.jsx';
import BankPage from './pages/Bank.jsx';
import OverviewPage from './pages/Dashboard.jsx';
import GeneratePage from './pages/Generate.jsx';
import ReportsPage from './pages/Reports.jsx';
import ReviewPage from './pages/Review.jsx';
import VerifierPage from './pages/Verifier.jsx';
import { AppDataProvider, useAppData } from './state/AppData.jsx';

// Navigation groups: create content, verify and decide, then the records it produces.
const NAV = [
  ['Workspace', [
    ['overview', 'Overview', 'layers'],
    ['generate', 'Generate', 'generate'],
    ['assessment', 'Assessment', 'assessment'],
  ]],
  ['Verification', [
    ['verify', 'PS2 Verifier', 'verify'],
    ['review', 'Review Queue', 'review'],
  ]],
  ['Records', [
    ['bank', 'Question Bank', 'bank'],
    ['reports', 'Reports', 'reports'],
  ]],
];
const TITLES = Object.fromEntries(NAV.flatMap(([, items]) => items.map(([id, label]) => [id, label])));
const ORDER = NAV.flatMap(([, items]) => items.map(([id]) => id));

function Shell({ initialPage }) {
  const { health, healthError, job, jobRunning, taxonomyError } = useAppData();
  const [page, setPage] = useState(initialPage);
  const [open, setOpen] = useState(false);   // mobile drawer / tablet rail expanded
  const [dir, setDir] = useState('fwd');     // page transition direction, from the sidebar order
  const navRef = useRef(null);
  const marker = useSlidingIndicator(navRef, '.rail-item.active', [page, open]);

  useEffect(() => {
    if (!open) return undefined;
    const onKey = (e) => { if (e.key === 'Escape') setOpen(false); };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [open]);

  useEffect(() => { document.title = `${TITLES[page] || 'GENVA'} · GENVA`; }, [page]);

  const go = (id) => {
    setDir(ORDER.indexOf(id) >= ORDER.indexOf(page) ? 'fwd' : 'back');
    setPage(id); setOpen(false); window.scrollTo?.({ top: 0 });
  };

  const item = ([id, label, icon]) => {
    const count = id === 'bank' ? health?.storage?.accepted_questions
      : id === 'review' ? health?.storage?.review_queue : undefined;
    return (
      <li key={id} className={page === id ? 'on' : undefined}>
        <button className={`rail-item ${page === id ? 'active' : ''}`} aria-current={page === id ? 'page' : undefined}
          onClick={() => go(id)} title={label}>
          <span className="rail-icon">
            <Icon name={icon} size={18} />
            {id === 'generate' && jobRunning && <span className="live-dot" aria-hidden="true" />}
          </span>
          <span className="rail-label">{label}</span>
          {typeof count === 'number' && (
            <span className={`rail-count ${id === 'review' && count > 0 ? 'attn' : ''}`} aria-label={`${count} items`}>{count}</span>
          )}
        </button>
      </li>
    );
  };

  return (
    <div className={`shell ${open ? 'nav-open' : ''}`}>
      <header className="appbar">
        <button className="icon-btn nav-toggle" onClick={() => setOpen((v) => !v)} aria-label={open ? 'Collapse navigation' : 'Expand navigation'}
          aria-expanded={open} aria-controls="app-nav">
          <Icon name={open ? 'close' : 'menu'} size={20} />
        </button>
        <button className="brand-btn" onClick={() => go('overview')} aria-label="GENVA overview"><Brand /></button>
        <span className="appbar-crumb" aria-hidden="true">{TITLES[page]}</span>
        <div className="appbar-right">
          {jobRunning && (
            <button className="job-indicator" onClick={() => go('generate')} data-testid="job-indicator"
              title="Go to the running generation job">
              <span className="pulse" aria-hidden="true" />
              <span><span className="ji-long">{job.demo ? 'Demo' : 'Generation'} running · </span>{job.generated_count}/{job.requested_count}</span>
            </button>
          )}
          <HealthBar health={health} error={healthError} />
        </div>
      </header>

      <nav id="app-nav" className="rail" aria-label="Sections" ref={navRef}>
        {marker && <span className="g-nav-marker" aria-hidden="true" style={{ transform: `translateY(${marker.y}px)`, height: marker.h }} />}
        {NAV.map(([group, items]) => (
          <div className="rail-group" key={group}>
            <div className="rail-heading">{group}</div>
            <ul>{items.map(item)}</ul>
          </div>
        ))}
        <div className="rail-foot">
          <span className="rail-foot-mark" aria-hidden="true" />
          <span className="rail-label">Intelligence. Verified.</span>
        </div>
      </nav>
      <div className="scrim" onClick={() => setOpen(false)} aria-hidden="true" />

      <main className="content" id="main">
        {taxonomyError && <div className="error">Could not load the domain / difficulty configuration: {taxonomyError}</div>}
        <div className={`page-enter dir-${dir}`} key={page}>
          {page === 'overview' && <OverviewPage go={go} />}
          {page === 'generate' && <GeneratePage onOpenBank={() => go('bank')} onOpenReview={() => go('review')} />}
          {page === 'assessment' && <AssessmentPage />}
          {page === 'bank' && <BankPage onGenerate={() => go('generate')} />}
          {page === 'reports' && <ReportsPage onGenerate={() => go('generate')} />}
          {page === 'verify' && <VerifierPage />}
          {page === 'review' && <ReviewPage />}
        </div>
      </main>
    </div>
  );
}

/** `initialPage` defaults to Generate (the primary workflow, and what the tests expect);
 *  the production entry point opens on the Overview. */
export default function App({ pollMs, initialPage = 'generate' }) {
  return (
    <ToastProvider>
      <AppDataProvider pollMs={pollMs}>
        <Shell initialPage={initialPage} />
      </AppDataProvider>
    </ToastProvider>
  );
}
