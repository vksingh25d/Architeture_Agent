import { Box, Card, List, ListItemButton, ListItemText, Typography } from '@mui/material';
import { useNavigate } from 'react-router-dom';
import { useApiMutation, useNotifications } from '../api/hooks';
import { ErrorAlert, Loading, PageHeader, fmtDate } from '../components/common';

export default function NotificationsPage() {
  const { data, isLoading, error } = useNotifications();
  const read = useApiMutation<{ id: string }>('post', (b) => `/notifications/${b.id}/read`, [['notifications']], () => ({}));
  const nav = useNavigate();
  return (
    <Box>
      <PageHeader title="Notifications" subtitle={`${data?.unread ?? 0} unread`} />
      {isLoading && <Loading />}
      <ErrorAlert error={error} />
      <Card>
        <List>
          {data?.items.map((n) => (
            <ListItemButton key={n.id} onClick={() => { read.mutate({ id: n.id }); if (n.link) nav(n.link); }} sx={{ borderLeft: 4, borderColor: n.is_read ? 'transparent' : 'primary.main' }}>
              <ListItemText primary={<Typography fontWeight={n.is_read ? 400 : 700}>{n.title}</Typography>} secondary={`${n.message} · ${fmtDate(n.created_date)}`} />
            </ListItemButton>
          ))}
          {data && !data.items.length && <Typography sx={{ p: 2 }} color="text.secondary">No notifications.</Typography>}
        </List>
      </Card>
    </Box>
  );
}
