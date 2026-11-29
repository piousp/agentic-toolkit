package fixture.metrics;

class Branches {
  int ifAndElseIf(int n) {
    if (n > 0) {
      return 1;
    } else if (n < 0) {
      return -1;
    } else {
      return 0;
    }
  }

  int switchCases(int n) {
    switch (n) {
      case 1:
        return 10;
      case 2:
        return 20;
      case 3:
        return 30;
      default:
        return 0;
    }
  }

  int arrowSwitch(int n) {
    return switch (n) {
      case 1, 2 -> 10;
      case 3 -> 30;
      default -> 0;
    };
  }

  int guardedCatch(String text) {
    try {
      return Integer.parseInt(text);
    } catch (NumberFormatException e) {
      return 0;
    }
  }

  int twoCatches(String text) {
    try {
      return Integer.parseInt(text);
    } catch (NumberFormatException e) {
      return 0;
    } catch (IllegalStateException e) {
      return -1;
    }
  }

  int unionCatch(String text) {
    try {
      return Integer.parseInt(text);
    } catch (NumberFormatException | IllegalStateException e) {
      return 0;
    }
  }

  boolean mixedLogic(boolean a, boolean b, boolean c) {
    return (a && b) || c;
  }

  int flagged(boolean flag) {
    return flag ? 1 : 0;
  }

  int loops(int[] rows) {
    int total = 0;
    for (int i = 0; i < rows.length; i++) {
      total += i;
    }
    for (int row : rows) {
      total += row;
    }
    while (total > 100) {
      total -= 100;
    }
    do {
      total += 1;
    } while (total < 0);
    return total;
  }
}
