import { Box, Button, Typography } from '@mui/material';
import { Link as RouterLink, useLocation } from 'react-router-dom';

export default function NotFoundPage() {
  const { pathname } = useLocation();
  return (
    <Box sx={{ textAlign: 'center', py: 8 }}>
      <Typography variant="h4" component="h1" gutterBottom>Page not found</Typography>
      <Typography color="text.secondary" sx={{ mb: 3 }}>Nothing exists at <code>{pathname}</code>. The link may be wrong or the item was removed.</Typography>
      <Button variant="contained" component={RouterLink} to="/">Back to the dashboard</Button>
    </Box>
  );
}
