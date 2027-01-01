# Java 工程实践

当本次修改涉及 Java 源码或 JVM 构建时选读。以项目声明的语言级别和运行环境为准。示例使用 Java 8 及以上可表达的语法，不要求现有工程为模板升级。

## 先确认类型与单位

- 业务金额使用 `BigDecimal` 或已约定的最小货币单位整数。小数从十进制字符串构造，精度和舍入规则在业务边界声明。比较数值前确认是否关心小数位数。
- 纯日期如入住日使用 `LocalDate`；跨系统事件优先传带时区或偏移的时间。计算当地业务日时显式注入业务时区和可替换时钟。
- 外部编号可能有前导零，应保留字符串。数量上限和长整型范围需在构造集合、索引或狭化转换前检查。
- 返回空列表、缺失值和调用失败是三种不同语义。公开方法写清可空性、集合可变性、单位、业务边界及异常条件。

## 示例：含首尾日期的受限日历查询

```java
import java.time.LocalDate;
import java.time.temporal.ChronoUnit;
import java.util.ArrayList;
import java.util.List;
import java.util.Objects;

final class CalendarDays {
    /**
     * 展示日历含结束日。最大天数由调用方根据页面容量传入。
     * 只遍历有效日期，避免在日期上限之后再加一天。
     */
    static List<LocalDate> inclusive(LocalDate start, LocalDate end, int maxDays) {
        Objects.requireNonNull(start, "开始日期不能为空");
        Objects.requireNonNull(end, "结束日期不能为空");
        long count = ChronoUnit.DAYS.between(start, end) + 1;
        if (maxDays < 1 || count < 1 || count > maxDays) {
            throw new IllegalArgumentException("日期范围无效或超过允许天数");
        }
        List<LocalDate> dates = new ArrayList<>((int) count);
        for (long offset = 0; offset < count; offset++) {
            dates.add(start.plusDays(offset));
        }
        return dates;
    }
}
```

**正例**：页面日历含结束日，2025-09-01 至 2025-09-05 返回5天。若用于计算住宿晚数，同样两日期应为4晚，需采用另一个明确的业务定义。

**反例**：将所有日期计算强制复用“天数加一”，造成结算多收一天费用。直接调用 `end.plusDays(1)` 也会使日期上限样例失败。

## 变更与测试

- 同一天、反向日期、跨月、闰年、刚好上限、超过上限各测一次。`LocalDate.MAX` 到自身的请求应得到一项。
- 用固定时钟测试午夜和夏令时变化。避免跨测试共享本地默认时区与可变静态变量。
- 资源明确关闭，异步执行显式处理异常、超时与取消。不要用公共线程池执行无界阻塞工作。
- 保留工程已有模块分层；领域计算不依赖控制器和持久化框架。新增通用方法应有明确调用者。

## 完成检查

- [ ] 构建 JDK、编译目标和生产运行时一致或经兼容测试。
- [ ] 中文注释覆盖关键业务条件和不直观的边界。
- [ ] 金额精度、日期语义、空值以及异常类型有固定样例。
- [ ] 修改未破坏调用者依赖的返回类型或集合行为。
