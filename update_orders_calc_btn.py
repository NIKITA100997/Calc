with open('frontend/src/pages/OrdersPage.tsx', 'r', encoding='utf-8') as f:
    text = f.read()

# 1. Add CalculatorOutlined
old_imp = '  PictureOutlined,\n}'
new_imp = '  PictureOutlined,\n  CalculatorOutlined,\n}'
if old_imp in text and 'CalculatorOutlined' not in text:
    text = text.replace(old_imp, new_imp, 1)

# 2. Add button to actions column
old_actions = """                {
                  title: '',
                  width: 110,
                  render: (_: any, r: any) => (
                    <Space size={4}>
                      <Tooltip title="Интерактивная схема полотна (сдвиг окна / решеток мышью)">"""

new_actions = """                {
                  title: '',
                  width: 190,
                  render: (_: any, r: any) => (
                    <Space size={4}>
                      <Tooltip title="Пересчитать и скорректировать дверь в калькуляторе">
                        <Button
                          size="small"
                          type="primary"
                          ghost
                          icon={<CalculatorOutlined />}
                          onClick={() => navigate(`/calculator?order_id=${selectedOrder.id}&item_id=${r.id}`)}
                        >
                          Пересчитать
                        </Button>
                      </Tooltip>
                      <Tooltip title="Интерактивная схема полотна (сдвиг окна / решеток мышью)">"""

if old_actions in text:
    text = text.replace(old_actions, new_actions, 1)

with open('frontend/src/pages/OrdersPage.tsx', 'w', encoding='utf-8') as f:
    f.write(text)

print('Updated OrdersPage.tsx!')

