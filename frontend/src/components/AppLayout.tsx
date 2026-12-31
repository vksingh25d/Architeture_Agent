import {
  AccountTree, Assessment, Assignment, Dashboard as DashboardIcon, DarkMode, Description, Gavel, History, LightMode, Logout, Menu as MenuIcon,
  MenuBook, Notifications, Policy, Psychology, Rule as RuleIcon, Search, Settings, SmartToy, UploadFile, VerifiedUser, CompareArrows, HelpOutline,
} from '@mui/icons-material';
import {
  AppBar, Avatar, Badge, Box, Chip, Divider, Drawer, IconButton, List, ListItemButton, ListItemIcon, ListItemText, ListSubheader, Toolbar, Tooltip, Typography,
  useMediaQuery, useTheme,
} from '@mui/material';
import { useState, type ReactNode } from 'react';
import { Link as RouterLink, Outlet, useLocation, useNavigate } from 'react-router-dom';
import { useAdapters, useNotifications } from '../api/hooks';
import { useAuth } from '../store/auth';
import { useUi } from '../store/ui';
import { brand } from '../theme';

const WIDTH = 256;
type Item = { to: string; label: string; icon: ReactNode; perm?: string };
const NAV: { group: string; items: Item[] }[] = [
  { group: 'Overview', items: [{ to: '/', label: 'Dashboard', icon: <DashboardIcon /> }, { to: '/notifications', label: 'Notifications', icon: <Notifications /> }] },
  {
    group: 'Architecture reviews',
    items: [
      { to: '/architectures', label: 'Architectures', icon: <AccountTree /> },
      { to: '/architectures/new', label: 'Submit architecture', icon: <UploadFile />, perm: 'architecture:write' },
      { to: '/evaluations', label: 'Evaluations', icon: <Assessment /> },
      { to: '/compare', label: 'Compare evaluations', icon: <CompareArrows /> },
    ],
  },
  {
    group: 'Governance',
    items: [
      { to: '/reviews', label: 'ARB reviews', icon: <Gavel />, perm: 'approval:decide' },
      { to: '/waivers', label: 'Waivers', icon: <VerifiedUser /> },
      { to: '/reports', label: 'Reports', icon: <Description /> },
      { to: '/audit', label: 'Audit trail', icon: <History />, perm: 'audit:read' },
    ],
  },
  {
    group: 'Knowledge & agents',
    items: [
      { to: '/templates', label: 'Templates', icon: <Assignment /> },
      { to: '/standards', label: 'Standards', icon: <Policy /> },
      { to: '/knowledge', label: 'Knowledge search', icon: <Search /> },
      { to: '/rules', label: 'Rules', icon: <RuleIcon /> },
      { to: '/agents', label: 'Agents', icon: <SmartToy /> },
    ],
  },
  { group: 'System', items: [{ to: '/admin', label: 'Administration', icon: <Settings />, perm: 'admin' }, { to: '/help', label: 'User guide', icon: <HelpOutline /> }] },
];

export default function AppLayout() {
  const theme = useTheme();
  const desktop = useMediaQuery(theme.breakpoints.up('md'));
  const [open, setOpen] = useState(false);
  const { user, logout, can } = useAuth();
  const { mode, toggleMode } = useUi();
  const { data: adapters } = useAdapters();
  const { data: notes } = useNotifications();
  const loc = useLocation();
  const nav = useNavigate();
  const mock = adapters ? Object.values(adapters.adapters).filter((n) => /mock|local|in-process/i.test(n)).length : 0;

  const drawer = (
    <Box sx={{ height: '100%', display: 'flex', flexDirection: 'column' }}>
      <Box sx={{ p: 2.5, background: brand.gradient, color: '#fff' }}>
        <Box sx={{ display: 'flex', alignItems: 'center', gap: 1.5 }}>
          <Psychology fontSize="large" />
          <Box>
            <Typography fontWeight={800} lineHeight={1.1}>Architecture</Typography>
            <Typography fontWeight={800} lineHeight={1.1}>Evaluation Agent</Typography>
          </Box>
        </Box>
      </Box>
      <List component="nav" aria-label="Main navigation" sx={{ flex: 1, overflowY: 'auto', py: 0 }}>
        {NAV.map((g) => (
          <Box key={g.group}>
            <ListSubheader sx={{ lineHeight: '32px', mt: 1, bgcolor: 'transparent' }}>{g.group}</ListSubheader>
            {g.items.filter((i) => !i.perm || can(i.perm)).map((i) => {
              const active = i.to === '/' ? loc.pathname === '/' : loc.pathname === i.to || (i.to !== '/architectures' && loc.pathname.startsWith(i.to + '/'));
              return (
                <ListItemButton key={i.to} component={RouterLink} to={i.to} selected={active} onClick={() => setOpen(false)}
                  sx={{ mx: 1, borderRadius: 2, '&.Mui-selected': { bgcolor: 'primary.main', color: '#fff', '& svg': { color: '#fff' } } }}>
                  <ListItemIcon sx={{ minWidth: 36 }}>{i.icon}</ListItemIcon>
                  <ListItemText primary={i.label} primaryTypographyProps={{ fontSize: 14, fontWeight: 500 }} />
                </ListItemButton>
              );
            })}
          </Box>
        ))}
      </List>
      <Divider />
      <Box sx={{ p: 1.5 }}>
        <Typography variant="caption" color="text.secondary">
          {adapters ? `${adapters.environment} · ${mock} mock/local adapter${mock === 1 ? '' : 's'}` : ''}
        </Typography>
      </Box>
    </Box>
  );

  return (
    <Box sx={{ display: 'flex', minHeight: '100vh' }}>
      <a href="#main" className="skip-link">Skip to main content</a>
      <AppBar position="fixed" color="inherit" elevation={0} sx={{ borderBottom: 1, borderColor: 'divider', width: { md: `calc(100% - ${WIDTH}px)` }, ml: { md: `${WIDTH}px` } }}>
        <Toolbar>
          {!desktop && (
            <IconButton edge="start" onClick={() => setOpen(true)} aria-label="Open navigation" sx={{ mr: 1 }}><MenuIcon /></IconButton>
          )}
          <Box sx={{ flex: 1, display: 'flex', gap: 1, alignItems: 'center' }}>
            {adapters?.auth_mode === 'demo' && <Chip size="small" color="warning" label="DEMO MODE · mock Azure adapters" />}
          </Box>
          <Tooltip title={mode === 'light' ? 'Dark mode' : 'Light mode'}>
            <IconButton onClick={toggleMode} aria-label="Toggle colour mode">{mode === 'light' ? <DarkMode /> : <LightMode />}</IconButton>
          </Tooltip>
          <Tooltip title="Notifications">
            <IconButton component={RouterLink} to="/notifications" aria-label={`Notifications, ${notes?.unread ?? 0} unread`}>
              <Badge badgeContent={notes?.unread ?? 0} color="error"><Notifications /></Badge>
            </IconButton>
          </Tooltip>
          <Tooltip title="User guide"><IconButton component={RouterLink} to="/help" aria-label="User guide"><MenuBook /></IconButton></Tooltip>
          <Box sx={{ display: { xs: 'none', sm: 'flex' }, alignItems: 'center', gap: 1, ml: 1 }}>
            <Avatar sx={{ width: 32, height: 32, bgcolor: 'primary.main', fontSize: 14 }}>{user?.display_name?.[0] ?? '?'}</Avatar>
            <Box>
              <Typography variant="body2" fontWeight={600} lineHeight={1.1}>{user?.display_name}</Typography>
              <Typography variant="caption" color="text.secondary">{user?.roles?.join(', ')}</Typography>
            </Box>
          </Box>
          <Tooltip title="Sign out">
            <IconButton onClick={() => { logout(); nav('/login'); }} aria-label="Sign out"><Logout /></IconButton>
          </Tooltip>
        </Toolbar>
      </AppBar>
      <Box component="aside" sx={{ width: { md: WIDTH }, flexShrink: { md: 0 } }}>
        {desktop ? (
          <Drawer variant="permanent" open sx={{ '& .MuiDrawer-paper': { width: WIDTH, boxSizing: 'border-box' } }}>{drawer}</Drawer>
        ) : (
          <Drawer variant="temporary" open={open} onClose={() => setOpen(false)} sx={{ '& .MuiDrawer-paper': { width: WIDTH } }}>{drawer}</Drawer>
        )}
      </Box>
      <Box component="main" id="main" tabIndex={-1} sx={{ flex: 1, p: { xs: 2, md: 4 }, mt: 8, width: { md: `calc(100% - ${WIDTH}px)` } }}>
        <Outlet />
      </Box>
    </Box>
  );
}
