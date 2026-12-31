import { Psychology } from '@mui/icons-material';
import { Alert, Avatar, Box, Button, Card, CardContent, Chip, List, ListItemAvatar, ListItemButton, ListItemText, Stack, Typography } from '@mui/material';
import { useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { api, errorMessage } from '../api/client';
import { useDemoUsers } from '../api/hooks';
import type { User } from '../api/types';
import { entraEnabled, loginRequest, msal } from '../auth/msal';
import { useAuth } from '../store/auth';
import { brand } from '../theme';

export default function LoginPage() {
  const { data: users } = useDemoUsers();
  const setSession = useAuth((s) => s.setSession);
  const nav = useNavigate();
  const [error, setError] = useState<string | null>(null);

  async function demoLogin(email: string) {
    try {
      const { data } = await api.post('/auth/demo-login', { email });
      setSession(data.access_token, data.user);
      const me = (await api.get<User>('/auth/me')).data;
      setSession(data.access_token, me);
      nav('/');
    } catch (e) {
      setError(errorMessage(e));
    }
  }

  return (
    <Box sx={{ minHeight: '100vh', display: 'grid', placeItems: 'center', background: brand.gradient, p: 2 }}>
      <Card sx={{ maxWidth: 520, width: '100%' }}>
        <CardContent sx={{ p: 4 }}>
          <Stack direction="row" spacing={1.5} alignItems="center" sx={{ mb: 1 }}>
            <Psychology color="primary" sx={{ fontSize: 44 }} />
            <Box>
              <Typography variant="h5" component="h1">Architecture Evaluation Agent</Typography>
              <Typography color="text.secondary">AI-assisted enterprise architecture reviews</Typography>
            </Box>
          </Stack>
          {error && <Alert severity="error" sx={{ my: 2 }}>{error}</Alert>}
          {entraEnabled ? (
            <Button fullWidth size="large" variant="contained" sx={{ mt: 3 }} onClick={() => msal?.loginRedirect(loginRequest)}>
              Sign in with Microsoft Entra ID
            </Button>
          ) : (
            <>
              <Alert severity="warning" sx={{ my: 2 }}>
                DEMO MODE: Entra ID is not configured, so pick a fictional demo user. Each one has a different role.
              </Alert>
              <List aria-label="Demo users">
                {users?.map((u) => (
                  <ListItemButton key={u.email} onClick={() => demoLogin(u.email)} sx={{ borderRadius: 2, mb: 0.5, border: 1, borderColor: 'divider' }}>
                    <ListItemAvatar><Avatar sx={{ bgcolor: 'primary.main' }}>{u.display_name[0]}</Avatar></ListItemAvatar>
                    <ListItemText primary={u.display_name} secondary={u.email} />
                    <Stack direction="row" spacing={0.5} sx={{ flexWrap: 'wrap', justifyContent: 'flex-end', maxWidth: 200 }}>
                      {u.roles.map((r) => <Chip key={r} size="small" label={r} />)}
                    </Stack>
                  </ListItemButton>
                ))}
              </List>
            </>
          )}
        </CardContent>
      </Card>
    </Box>
  );
}
