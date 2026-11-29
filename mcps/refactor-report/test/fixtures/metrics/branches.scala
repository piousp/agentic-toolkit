package fixture.metrics

object Branches {
  def ifAndElseIf(n: Int): Int = {
    if (n > 0) {
      1
    } else if (n < 0) {
      -1
    } else {
      0
    }
  }

  def matchCases(x: Int, flag: Boolean): Int = {
    x match {
      case 1 => 10
      case 2 => 20
      case _ if flag => 30
      case _ => 0
    }
  }

  def caught(text: String): Int = {
    try risky(text) catch {
      case e: NumberFormatException => 0
    }
  }

  def mixedLogic(a: Boolean, b: Boolean, c: Boolean): Boolean = {
    (a && b) || c
  }

  def trailingOperators(a: Boolean, b: Boolean, c: Boolean): Boolean = {
    a &&
    b &&
    c
  }

  def inlineOperators(a: Boolean, b: Boolean, c: Boolean): Boolean = {
    a && b && c
  }

  def mixedTrailing(a: Boolean, b: Boolean, c: Boolean): Boolean = {
    a && b ||
    c
  }

  def loops(rows: List[Int]): Int = {
    var total = 0
    while (total > 100) {
      total -= 100
    }
    do {
      total += 1
    } while (total < 0)
    for (row <- rows) {
      total += row
    }
    total
  }

  def forGuards(xs: List[Int], ys: List[Int]): List[Int] =
    for (x <- xs if x > 0; y <- ys if y > x) yield x + y

  def risky(text: String): Int = text.toInt
}
