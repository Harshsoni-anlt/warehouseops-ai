import React, { useState, useEffect, useCallback } from 'react';
import {
  Box,
  Card,
  CardContent,
  Typography,
  Table,
  TableBody,
  TableCell,
  TableContainer,
  TableHead,
  TableRow,
  Paper,
  Chip,
  TextField,
  InputAdornment,
  Grid,
  Alert,
  CircularProgress,
  IconButton,
  Badge,
  Tabs,
  Tab,
  FormControl,
  InputLabel,
  Select,
  MenuItem,
} from '@mui/material';
import {
  Search as SearchIcon,
  Inventory as InventoryIcon,
  Warning as WarningIcon,
  Refresh as RefreshIcon,
} from '@mui/icons-material';
import { inventoryAPI, InventoryItem } from '../services/inventoryAPI';
import { TabPanel } from '../components/common';

const InventoryPage: React.FC = () => {
  const [inventoryItems, setInventoryItems] = useState<InventoryItem[]>([]);
  const [filteredItems, setFilteredItems] = useState<InventoryItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [searchTerm, setSearchTerm] = useState('');
  const [prefixFilter, setPrefixFilter] = useState('all');
  const [tabValue, setTabValue] = useState(0);
  const [prefixes, setPrefixes] = useState<string[]>(['all']);

  useEffect(() => {
    fetchInventoryItems();
  }, []);

  const filterItems = useCallback(() => {
    let filtered = inventoryItems;

    // Filter by search term
    if (searchTerm) {
      filtered = filtered.filter(item =>
        item.sku.toLowerCase().includes(searchTerm.toLowerCase()) ||
        item.name.toLowerCase().includes(searchTerm.toLowerCase()) ||
        item.location.toLowerCase().includes(searchTerm.toLowerCase())
      );
    }

    // Filter by SKU prefix
    if (prefixFilter !== 'all') {
      filtered = filtered.filter(item => item.sku.startsWith(prefixFilter));
    }

    setFilteredItems(filtered);
  }, [inventoryItems, searchTerm, prefixFilter]);

  useEffect(() => {
    filterItems();
  }, [filterItems]);

  const fetchInventoryItems = async () => {
    try {
      setLoading(true);
      setError(null);
      const items = await inventoryAPI.getAllItems();
      setInventoryItems(items);
      
      // The SKU prefixes present in the data
      const uniquePrefixes = new Set<string>(['all']);
      items.forEach(item => {
        // The first three characters of the SKU
        if (item.sku && item.sku.length >= 3) {
          const prefix = item.sku.substring(0, 3).toUpperCase();
          uniquePrefixes.add(prefix);
        }
      });
      setPrefixes(Array.from(uniquePrefixes).sort((a, b) => a.localeCompare(b)));
    } catch (err) {
      setError('Failed to fetch inventory items');
      // console.error('Error fetching inventory items:', err);
    } finally {
      setLoading(false);
    }
  };

  const getLowStockItems = () => {
    return inventoryItems.filter(item => item.quantity < item.reorder_point);
  };

  const getPrefixItems = (prefix: string) => {
    return inventoryItems.filter(item => item.sku.startsWith(prefix));
  };

  const getStockStatus = (item: InventoryItem) => {
    if (item.quantity === 0) return { status: 'Out of Stock', color: 'error' as const };
    if (item.quantity < item.reorder_point) return { status: 'Low Stock', color: 'warning' as const };
    if (item.quantity < item.reorder_point * 1.5) return { status: 'Medium Stock', color: 'info' as const };
    return { status: 'In Stock', color: 'success' as const };
  };

  const handleTabChange = (event: React.SyntheticEvent, newValue: number) => {
    setTabValue(newValue);
  };

  if (loading) {
    return (
      <Box display="flex" justifyContent="center" alignItems="center" minHeight="400px">
        <CircularProgress />
      </Box>
    );
  }

  if (error) {
    return (
      <Box p={3}>
        <Alert severity="error" action={
          <IconButton color="inherit" size="small" onClick={fetchInventoryItems}>
            <RefreshIcon />
          </IconButton>
        }>
          {error}
        </Alert>
      </Box>
    );
  }

  return (
    <Box sx={{ p: 3 }}>
      <Box display="flex" justifyContent="space-between" alignItems="center" mb={3}>
        <Typography variant="h4" component="h1" gutterBottom>
          <InventoryIcon sx={{ mr: 1, verticalAlign: 'middle' }} />
          Inventory Management
        </Typography>
        <IconButton onClick={fetchInventoryItems} color="primary">
          <RefreshIcon />
        </IconButton>
      </Box>

      {/* Summary Cards */}
      <Grid container spacing={3} sx={{ mb: 3 }}>
        <Grid item xs={12} sm={6} md={3}>
          <Card>
            <CardContent>
              <Typography color="textSecondary" gutterBottom>
                Total Products
              </Typography>
              <Typography variant="h4">
                {inventoryItems.length}
              </Typography>
            </CardContent>
          </Card>
        </Grid>
        <Grid item xs={12} sm={6} md={3}>
          <Card>
            <CardContent>
              <Typography color="textSecondary" gutterBottom>
                Low Stock Items
              </Typography>
              <Typography variant="h4" color="warning.main">
                <Badge badgeContent={getLowStockItems().length} color="warning">
                  <WarningIcon />
                </Badge>
              </Typography>
            </CardContent>
          </Card>
        </Grid>
        <Grid item xs={12} sm={6} md={3}>
          <Card>
            <CardContent>
              <Typography color="textSecondary" gutterBottom>
                Total Value
              </Typography>
              <Typography variant="h4">
                N/A
              </Typography>
              <Typography variant="caption" color="text.secondary">
                Cost data not available
              </Typography>
            </CardContent>
          </Card>
        </Grid>
        <Grid item xs={12} sm={6} md={3}>
          <Card>
            <CardContent>
              <Typography color="textSecondary" gutterBottom>
                SKU prefixes
              </Typography>
              <Typography variant="h4">
                {prefixes.length - 1}
              </Typography>
            </CardContent>
          </Card>
        </Grid>
      </Grid>

      {/* Filters */}
      <Card sx={{ mb: 3 }}>
        <CardContent>
          <Grid container spacing={2} alignItems="center">
            <Grid item xs={12} sm={6} md={4}>
              <TextField
                fullWidth
                placeholder="Search products..."
                value={searchTerm}
                onChange={(e) => setSearchTerm(e.target.value)}
                InputProps={{
                  startAdornment: (
                    <InputAdornment position="start">
                      <SearchIcon />
                    </InputAdornment>
                  ),
                }}
              />
            </Grid>
            <Grid item xs={12} sm={6} md={4}>
              <FormControl fullWidth>
                <InputLabel>SKU prefix</InputLabel>
                <Select
                  value={prefixFilter}
                  label="SKU prefix"
                  onChange={(e) => setPrefixFilter(e.target.value)}
                >
                  {prefixes.map((prefix) => (
                    <MenuItem key={prefix} value={prefix}>
                      {prefix === 'all' ? 'All prefixes' : prefix}
                    </MenuItem>
                  ))}
                </Select>
              </FormControl>
            </Grid>
            <Grid item xs={12} sm={12} md={4}>
              <Typography variant="body2" color="textSecondary">
                Showing {filteredItems.length} of {inventoryItems.length} products
              </Typography>
            </Grid>
          </Grid>
        </CardContent>
      </Card>

      {/* Tabs */}
      <Box sx={{ borderBottom: 1, borderColor: 'divider' }}>
        <Tabs value={tabValue} onChange={handleTabChange} aria-label="inventory tabs">
          <Tab label="All Products" />
          <Tab 
            label={
              <Badge badgeContent={getLowStockItems().length} color="warning">
                Low Stock
              </Badge>
            } 
          />
          <Tab label="PCH SKUs" />
          <Tab label="TCH SKUs" />
          <Tab label="CSN SKUs" />
        </Tabs>
      </Box>

      {/* All Products Tab */}
      <TabPanel value={tabValue} index={0} idPrefix="inventory">
        <InventoryTable items={filteredItems} />
      </TabPanel>

      {/* Low Stock Tab */}
      <TabPanel value={tabValue} index={1} idPrefix="inventory">
        <InventoryTable items={getLowStockItems()} />
      </TabPanel>

      {/* SKU prefix tabs */}
      <TabPanel value={tabValue} index={2} idPrefix="inventory">
        <InventoryTable items={getPrefixItems('PCH')} />
      </TabPanel>

      <TabPanel value={tabValue} index={3} idPrefix="inventory">
        <InventoryTable items={getPrefixItems('TCH')} />
      </TabPanel>

      <TabPanel value={tabValue} index={4} idPrefix="inventory">
        <InventoryTable items={getPrefixItems('CSN')} />
      </TabPanel>
    </Box>
  );
};

interface InventoryTableProps {
  items: InventoryItem[];
}

const InventoryTable: React.FC<Readonly<InventoryTableProps>> = ({ items }) => {
  const getStockStatus = (item: InventoryItem) => {
    if (item.quantity === 0) return { status: 'Out of Stock', color: 'error' as const };
    if (item.quantity < item.reorder_point) return { status: 'Low Stock', color: 'warning' as const };
    if (item.quantity < item.reorder_point * 1.5) return { status: 'Medium Stock', color: 'info' as const };
    return { status: 'In Stock', color: 'success' as const };
  };

  if (items.length === 0) {
    return (
      <Alert severity="info">
        No inventory items found matching the current filters.
      </Alert>
    );
  }

  return (
    <TableContainer component={Paper}>
      <Table>
        <TableHead>
          <TableRow>
            <TableCell>SKU</TableCell>
            <TableCell>Product Name</TableCell>
            <TableCell>Quantity</TableCell>
            <TableCell>Location</TableCell>
            <TableCell>Reorder Point</TableCell>
            <TableCell>Status</TableCell>
            <TableCell>Last Updated</TableCell>
          </TableRow>
        </TableHead>
        <TableBody>
          {items.map((item) => {
            const stockStatus = getStockStatus(item);
            return (
              <TableRow key={item.sku} hover>
                <TableCell>
                  <Typography variant="body2" fontWeight="bold">
                    {item.sku}
                  </Typography>
                </TableCell>
                <TableCell>
                  <Typography variant="body2">
                    {item.name}
                  </Typography>
                </TableCell>
                <TableCell>
                  <Typography variant="body2" fontWeight="bold">
                    {item.quantity.toLocaleString()}
                  </Typography>
                </TableCell>
                <TableCell>
                  <Typography variant="body2" color="textSecondary">
                    {item.location}
                  </Typography>
                </TableCell>
                <TableCell>
                  <Typography variant="body2">
                    {item.reorder_point}
                  </Typography>
                </TableCell>
                <TableCell>
                  <Chip
                    label={stockStatus.status}
                    color={stockStatus.color}
                    size="small"
                  />
                </TableCell>
                <TableCell>
                  <Typography variant="body2" color="textSecondary">
                    {new Date(item.updated_at).toLocaleDateString()}
                  </Typography>
                </TableCell>
              </TableRow>
            );
          })}
        </TableBody>
      </Table>
    </TableContainer>
  );
};


export default InventoryPage;
