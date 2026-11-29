package fixture.metrics;

class Units {
  Units(int seed) {
    if (seed < 0) { throw new IllegalArgumentException("seed"); }
  }

  void container(java.util.List<Integer> rows) {
    rows.forEach(row -> {
      if (row > 0) { System.out.println(row); }
    });
  }
}
